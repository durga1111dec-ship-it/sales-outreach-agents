"""CLI: python -m outreach harbor-pine-realty"""
import sys

from . import data
from .graph import Runner
from .llm import from_env


def main(argv):
    if len(argv) != 1 or argv[0] not in data.list_prospects():
        print("usage: python -m outreach <prospect-id>\nprospects: " + ", ".join(data.list_prospects()))
        return 2
    runner = Runner(llm=from_env())
    s = runner.start("cli", data.load_prospect(argv[0]), data.load_offer())
    for t in s["trace"]:
        print("[%s] %s" % (t["agent"], t["summary"]))
    if not s["awaiting_approval"]:
        return 0
    print("\nSubject: %s\n\n%s\n" % (s["draft"]["subject"], s["draft"]["body"]))
    for i in s["review"]["issues"]:
        print("! " + i["message"])
    choice = input("Approve and queue? [y = approve / n = reject]: ").strip().lower()
    s = runner.decide("cli", {"action": "approve" if choice == "y" else "reject"})
    print("Status:", s["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
