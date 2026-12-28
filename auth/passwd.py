#!/usr/bin/env python3
"""Hashes a password read from stdin for AUTH_PASSWORD_HASH (used by tools/manage.sh auth set)."""
import sys

from app import hash_password


def main():
    password = sys.stdin.readline().rstrip('\r\n')
    if not password:
        sys.exit(1)
    print(hash_password(password))


if __name__ == '__main__':
    main()
