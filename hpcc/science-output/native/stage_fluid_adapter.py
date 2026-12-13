"""Prepare an isolated output-only patch for a pinned OpenFOAM adapter source."""
import argparse
from pathlib import Path
import shutil


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Incompatible adapter source at {old!r}")
    return text.replace(old, new, 1)


def stage(source, destination):
    source = source.resolve(strict=True)
    destination = destination.resolve()
    if destination.exists() or source in destination.parents:
        raise ValueError("Use a private build directory")
    header = (source / "Adapter.H").read_text()
    header = replace_once(header, '#include "fvMesh.H"',
                          '#include "fvMesh.H"\n#include "ScienceOutput.H"')
    header = replace_once(header, "    const Foam::fvMesh& mesh_;",
                          "    const Foam::fvMesh& mesh_;\n"
                          "    Foam::autoPtr<Foam::SeagrassScienceOutput> science_;")
    code = (source / "Adapter.C").read_text()
    execute_anchor = "    // As soon as OpenFOAM writes the results"
    code = replace_once(code, execute_anchor, """    if (science_.valid() && isCouplingTimeWindowComplete() && !requiresReadingCheckpoint())
    {
        science_->observe(!isCouplingOngoing());
    }

""" + execute_anchor)
    configure_anchor = "void preciceAdapter::Adapter::configure()\ntry\n{"
    code = replace_once(code, configure_anchor, configure_anchor + """
    if (const char* root = std::getenv("SEAGRASS_SCIENCE_ROOT"))
    {
        science_.reset(new Foam::SeagrassScienceOutput(runTime_, mesh_, root));
    }

""")
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(
        ".git", "lnInclude", "linux*", "*.log", "__pycache__"))
    shutil.copy2(Path(__file__).with_name("ScienceOutput.H"), destination / "ScienceOutput.H")
    (destination / "Adapter.H").write_text(header)
    (destination / "Adapter.C").write_text(code)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    stage(**vars(parser.parse_args()))
