import sys


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    from . import run
    run.run(dry="dry" in a)


if __name__ == "__main__":
    main()
