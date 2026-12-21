"""pivot FILE.piv          runs the file
pivot check FILE.piv    parses the file and reports errors without running it"""
import sys
from pathlib import Path

from pivot.lang import VERSION, PivotError, parse, run


def main():
    args = sys.argv[1:]
    checking = args[:1] == ["check"]
    if checking:
        args = args[1:]
    if len(args) != 1 or args[0] in ("-h", "--help"):
        print(f"Pivot {VERSION}\n{__doc__}", file=sys.stderr)
        return 2
    try:
        text = Path(args[0]).read_text(encoding="utf-8")
        if checking:
            parse(text)
        else:
            run(text, print)
    except (PivotError, OSError) as e:
        print(f"{args[0]}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
