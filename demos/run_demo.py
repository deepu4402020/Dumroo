"""One command for the complete, isolated judging run."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacks.run_all import main as attacks
from demos.run_teamwork import main as teamwork

if __name__ == "__main__":
    print("AgentNet | Teamwork | Local signed requests")
    teamwork()
    sys.exit(attacks())
