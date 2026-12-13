"""Enable accepted-window fluid output only in a new, private staged case."""
import argparse
from pathlib import Path
import re


AVERAGE = """
seagrassFieldAverage
{
    type fieldAverage;
    libs (fieldFunctionObjects);
    restartOnRestart false;
    restartOnOutput false;
    fields
    (
        U { mean yes; prime2Mean yes; base time; }
        p { mean yes; prime2Mean yes; base time; }
        k { mean yes; prime2Mean yes; base time; }
        omega { mean yes; prime2Mean yes; base time; }
        nut { mean yes; prime2Mean yes; base time; }
    );
}
"""


def configure(review):
    system = review / "review" / "fluid" / "system"
    control = system / "controlDict"
    options = system / "scienceOutput"
    if not (review / "REVIEW_REQUIRED.json").is_file() or options.exists():
        raise ValueError("Require a fresh science review configuration")
    text = control.read_text()
    text, n = re.subn(r'^\s*#include "scienceFunctions"\s*$', '', text, flags=re.M)
    if n != 1:
        raise ValueError("Ambiguous tentative science function list")
    source = (system / "scienceFunctions").read_text()
    with options.open("x") as stream:
        stream.write("FoamFile { version 2.0; format ascii; class dictionary; object scienceOutput; }\n")
        stream.write(source)
        stream.write(AVERAGE)
    control.write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    configure(parser.parse_args().review)
