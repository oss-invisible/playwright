"""The site of a scene of ``parts.py`` in a process of its own: the port on standard output, then it serves until its standard input closes.

    python probe/e2/site_apart.py <scenario>
"""
import sys

import parts


def main():
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case

    with parts.site_of(case, sys.argv[1]) as site:
        print(site._server.server_address[1], flush=True)
        sys.stdin.read()


if __name__ == "__main__":
    main()
