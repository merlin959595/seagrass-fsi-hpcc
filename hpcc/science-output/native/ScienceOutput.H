#ifndef SeagrassScienceOutput_H
#define SeagrassScienceOutput_H

#include "Time.H"
#include "fvMesh.H"
#include "functionObject.H"
#include "pointIOField.H"
#include "PstreamReduceOps.H"
#include "OFstream.H"
#include "OSspecific.H"
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sys/wait.h>
#include <unistd.h>

namespace Foam
{

// Owned by the coupling adapter. Only the accepted branch can call observe().
class SeagrassScienceOutput
{
    const Time& time_;
    const fvMesh& mesh_;
    const fileName root_;
    autoPtr<functionObject> probes_, cuts_, shear_, bed_, average_;
    long long previousUs_, deltaUs_;
    const long long sessionStartUs_;
    long long averageStartUs_;
    const long long referenceUs_;

    static long long microseconds(scalar value)
    {
        const auto result = std::llround(value*1e6);
        if (mag(value*1e6 - result) > 1e-4)
        {
            FatalErrorInFunction << "Time is off the integer microsecond grid"
                << exit(FatalError);
        }
        return result;
    }

    static void sample(functionObject& object)
    {
        if (!object.execute() || !object.write())
        {
            FatalErrorInFunction << "Cannot write " << object.name() << exit(FatalError);
        }
    }

    void writeNative(const regIOobject& item, const fileName& dir) const
    {
        mkDir(dir);
        OFstream stream(dir/item.name(), IOstreamOption::BINARY);
        stream.precision(time_.controlDict().lookupOrDefault<label>("writePrecision", 12));
        IOobject header(item);
        header.instance() = time_.timeName();
        if (!header.writeHeader(stream, item.type()) || !item.writeData(stream) || !stream.good())
        {
            FatalErrorInFunction << "Cannot write science field " << item.name()
                << exit(FatalError);
        }
        IOobject::writeEndDivider(stream);
    }

    void archiveFrame(long long t) const
    {
        const fileName raw = root_/"fluid-raw"/Foam::name(static_cast<int64_t>(t));
        const fileName rank = raw/Foam::name(Pstream::myProcNo());
        if (isDir(rank))
        {
            FatalErrorInFunction << "Duplicate science frame " << rank << exit(FatalError);
        }

        for (const word& name : wordList{"U", "p", "k", "omega", "nut", "phi", "pointDisplacement"})
        {
            writeNative(mesh_.lookupObject<regIOobject>(name), rank);
        }
        for (const word& name : wordList{"Uf", "meshPhi", "cellDisplacement"})
        {
            if (mesh_.foundObject<regIOobject>(name))
            {
                writeNative(mesh_.lookupObject<regIOobject>(name), rank);
            }
        }
        pointIOField points
        (
            IOobject("points", time_.timeName(), polyMesh::meshSubDir, mesh_,
                     IOobject::NO_READ, IOobject::NO_WRITE, false),
            mesh_.points()
        );
        writeNative(points, rank/"polyMesh");

        // A collective fences all closed writer streams before the master seals.
        bool sealed = true;
        reduce(sealed, andOp<bool>());
        if (Pstream::master())
        {
            const char* command = std::getenv("SEAGRASS_SCIENCE_SEAL");
            if (!command || command[0] != '/')
            {
                sealed = false;
            }
            else
            {
                const std::string stamp = std::to_string(t);
                const std::string ranks = std::to_string(Pstream::nProcs());
                const pid_t pid = fork();
                if (pid == 0)
                {
                    execl(command, command, root_.c_str(), stamp.c_str(), ranks.c_str(),
                          static_cast<char*>(nullptr));
                    _exit(127);
                }
                int status = 0;
                pid_t done = -1;
                if (pid > 0)
                {
                    do { done = waitpid(pid, &status, 0); } while (done < 0 && errno == EINTR);
                }
                sealed = done == pid && pid > 0 && WIFEXITED(status) && WEXITSTATUS(status) == 0;
            }
        }
        reduce(sealed, andOp<bool>());
        if (!sealed)
        {
            FatalErrorInFunction << "Science archive verification failed at " << static_cast<int64_t>(t)
                << exit(FatalError);
        }
    }

    void restoreAverages()
    {
        const fileName checkpoint = time_.timePath();
        const fileName stamp = checkpoint/"uniform"/"seagrassScienceAverage";
        if (isFile(stamp))
        {
            std::ifstream state(stamp.c_str());
            long long start = -1, end = -1, delta = -1;
            std::string extra;
            if (!(state >> start >> end >> delta) || (state >> extra) ||
                start < 0 || start >= end || end != sessionStartUs_ ||
                delta != deltaUs_ || (end-start) % deltaUs_)
            {
                FatalErrorInFunction << "Invalid scientific averaging checkpoint " << stamp
                    << exit(FatalError);
            }
            if (!isFile(checkpoint/"uniform"/"functionObjects"/"functionObjectProperties"))
            {
                FatalErrorInFunction << "Missing native fieldAverage properties" << exit(FatalError);
            }
            for (const word& field : wordList{"U", "p", "k", "omega", "nut"})
            {
                if (!isFile(checkpoint/(field + "Mean")) ||
                    !isFile(checkpoint/(field + "Prime2Mean")))
                {
                    FatalErrorInFunction << "Missing averaging state for " << field << exit(FatalError);
                }
            }
            averageStartUs_ = start;
        }
        else if (std::getenv("SEAGRASS_SCIENCE_REQUIRE_STATS") || isFile(checkpoint/"UMean"))
        {
            FatalErrorInFunction << "Scientific averaging continuation requires its checkpoint"
                << exit(FatalError);
        }

        auto earliest = static_cast<int64_t>(averageStartUs_);
        auto latest = earliest;
        reduce(earliest, minOp<int64_t>());
        reduce(latest, maxOp<int64_t>());
        if (earliest != latest)
        {
            FatalErrorInFunction << "Inconsistent scientific averaging epoch across ranks"
                << exit(FatalError);
        }
    }

    void writeAverages(long long now)
    {
        if (!average_->write())
        {
            FatalErrorInFunction << "Cannot write native online averages" << exit(FatalError);
        }
        const auto uniform = time_.timePath()/"uniform";
        mkDir(uniform);
        OFstream stream(uniform/"seagrassScienceAverage");
        stream << static_cast<int64_t>(averageStartUs_) << ' '
            << static_cast<int64_t>(now) << ' ' << static_cast<int64_t>(deltaUs_) << nl;
        if (!stream.good())
        {
            FatalErrorInFunction << "Cannot persist scientific averaging identity" << exit(FatalError);
        }
    }

public:
    SeagrassScienceOutput(const Time& runTime, const fvMesh& mesh, const fileName& root)
    :
        time_(runTime),
        mesh_(mesh),
        root_(root),
        previousUs_(microseconds(runTime.value())),
        deltaUs_(microseconds(runTime.deltaTValue())),
        sessionStartUs_(previousUs_),
        averageStartUs_(previousUs_),
        referenceUs_(std::getenv("SEAGRASS_SCIENCE_REFERENCE_US")
            ? std::stoll(std::getenv("SEAGRASS_SCIENCE_REFERENCE_US")) : 0)
    {
        if (!root_.isAbsolute() || !isDir(root_) || deltaUs_ <= 0 ||
            previousUs_ % deltaUs_ || 5000 % deltaUs_ || 10000 % deltaUs_ ||
            25000 % deltaUs_ || referenceUs_ < 0 || referenceUs_ % deltaUs_)
        {
            FatalErrorInFunction << "Invalid science root or physical sampling phase"
                << exit(FatalError);
        }
        restoreAverages();
        IOdictionary options
        (
            IOobject("scienceOutput", time_.system(), mesh_, IOobject::MUST_READ,
                     IOobject::NO_WRITE, false)
        );
        probes_ = functionObject::New("scienceProbes", time_, options.subDict("scienceProbes"));
        cuts_ = functionObject::New("scienceCuts", time_, options.subDict("scienceCuts"));
        shear_ = functionObject::New("scienceShear", time_, options.subDict("scienceShear"));
        bed_ = functionObject::New("scienceBed", time_, options.subDict("scienceBed"));
        average_ = functionObject::New("seagrassFieldAverage", time_, options.subDict("seagrassFieldAverage"));
    }

    void observe(bool finalWindow)
    {
        const long long now = microseconds(time_.value());
        if (now != previousUs_ + deltaUs_)
        {
            FatalErrorInFunction << "Missing or repeated native accepted time " << static_cast<int64_t>(now)
                << exit(FatalError);
        }
        previousUs_ = now;
        sample(probes_());
        const bool reference = referenceUs_ && now % referenceUs_ == 0;
        if (reference || now % 5000 == 0)
        {
            sample(cuts_());
        }
        if (reference || now % 10000 == 0)
        {
            sample(shear_());
            sample(bed_());
        }
        if (!average_->execute())
        {
            FatalErrorInFunction << "Online field averaging failed" << exit(FatalError);
        }
        if (reference || now % 25000 == 0)
        {
            archiveFrame(now);
        }
        // Freeze averaging field files alongside the final native time. The
        // parent solver still owns the actual checkpoint write and its policy.
        if (finalWindow || time_.writeTime())
        {
            writeAverages(now);
        }
        if (Pstream::master())
        {
            Info<< "SEAGRASS_SCIENCE_FLUID_ACCEPTED time_us=" << static_cast<int64_t>(now)
                << " session_start_us=" << static_cast<int64_t>(sessionStartUs_)
                << " cuts=" << (reference || now % 5000 == 0)
                << " bed=" << (reference || now % 10000 == 0)
                << " volume=" << (reference || now % 25000 == 0)
                << " stats_start_us=" << static_cast<int64_t>(averageStartUs_) << nl;
        }
    }
};

}
#endif
