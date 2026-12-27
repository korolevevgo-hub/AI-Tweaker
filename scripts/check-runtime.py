"""Refuse to package a desktop interpreter with obsolete bundled libraries."""

import platform
import sqlite3
import ssl
import sys


def main():
    print(platform.python_implementation(), platform.python_version(),
          ssl.OPENSSL_VERSION, "SQLite", sqlite3.sqlite_version, flush=True)
    if (sys.implementation.name != "cpython" or sys.version_info[:3] != (3, 14, 11)
            or not ssl.OPENSSL_VERSION.startswith("OpenSSL ")
            # OpenSSL 3 stores the patch number in the fourth tuple field.
            or (*ssl.OPENSSL_VERSION_INFO[:2], ssl.OPENSSL_VERSION_INFO[3]) < (3, 5, 10)
            or sqlite3.sqlite_version_info < (3, 55, 0)):
        sys.exit("Unexpected desktop runtime. Check the release interpreter and bundled libraries.")


if __name__ == "__main__":
    main()
