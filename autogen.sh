#!/bin/sh
# Run this to generate all the initial makefiles, etc.

set -e

# Exit on pipe fails (if possible)
( set -o pipefail 2> /dev/null ) || true

# Basedir
srcdir=$(dirname "$0")
test -z "$srcdir" && srcdir=.
case "$srcdir" in
    /*) ;;
    *) srcdir=$(cd "$srcdir" && pwd) ;;
esac

ORIGDIR=$(pwd)
PROJECT=cherokee

# Include the project m4 macros
ACLOCAL_FLAGS="${ACLOCAL_FLAGS:+$ACLOCAL_FLAGS }-I m4"

# Check for the tools
DIE=0

: "${AUTOMAKE:=automake}"
: "${ACLOCAL:=aclocal}"
: "${AUTOCONF:=autoconf}"
: "${AUTOHEADER:=autoheader}"

if command -v glibtool >/dev/null 2>&1; then
    : "${LIBTOOL:=glibtool}"
    : "${LIBTOOLIZE:=glibtoolize}"
else
    : "${LIBTOOL:=libtool}"
    : "${LIBTOOLIZE:=libtoolize}"
fi

version_ge() {
    awk -v have="$1" -v need="$2" 'BEGIN {
        n = split(have, h, ".");
        m = split(need, r, ".");
        for (i = 1; i <= (n > m ? n : m); i++) {
            hv = (i <= n ? h[i] + 0 : 0);
            rv = (i <= m ? r[i] + 0 : 0);
            if (hv > rv) exit 0;
            if (hv < rv) exit 1;
        }
        exit 0;
    }'
}

extract_version() {
    "$1" --version 2>/dev/null | sed -n \
        '1s/^[^0-9]*\([0-9][0-9]*\(\.[0-9][0-9]*\)\{0,2\}\).*/\1/p'
}

if ! "$AUTOCONF" --version >/dev/null 2>&1; then
    printf '\nYou must have autoconf installed to compile %s.\n' "$PROJECT"
    printf 'Install the autoconf package for your distribution.\n'
    DIE=1
else
    ac_version=$(extract_version "$AUTOCONF")
    if ! version_ge "${ac_version:-0}" 2.71; then
        printf '\nautoconf 2.71 or newer is required (found %s).\n' "${ac_version:-unknown}"
        DIE=1
    fi
fi

if ! "$LIBTOOL" --version >/dev/null 2>&1; then
    printf '\nYou must have libtool installed to compile %s.\n' "$PROJECT"
    printf 'Install the libtool package for your distribution.\n'
    DIE=1
else
    lt_version=$(extract_version "$LIBTOOL")
    if ! version_ge "${lt_version:-0}" 2.4.2; then
        printf '\nlibtool 2.4.2 or newer is required (found %s).\n' "${lt_version:-unknown}"
        DIE=1
    fi
fi

if ! "$AUTOMAKE" --version >/dev/null 2>&1; then
    printf '\nYou must have automake installed to compile %s.\n' "$PROJECT"
    printf 'Install the automake package for your distribution.\n'
    DIE=1
else
    am_version=$(extract_version "$AUTOMAKE")
    if ! version_ge "${am_version:-0}" 1.11.2; then
        printf '\nautomake 1.11.2 or newer is required (found %s).\n' "${am_version:-unknown}"
        DIE=1
    fi
fi

# Bootstrap runs Python before configure. Use the same interpreter for both.
PYTHON3=${PYTHON3:-${PYTHON:-}}
for arg in "$@"; do
    case "$arg" in
        --with-python=*) PYTHON3=${arg#*=} ;;
    esac
done

printf 'Checking for Python 3.14+ ...'
python_check='import sys; sys.exit(sys.version_info < (3, 14))'
python_ok=no
if [ -n "$PYTHON3" ]; then
    if "$PYTHON3" -c "$python_check" >/dev/null 2>&1; then
        PYTHON3=$(command -v "$PYTHON3")
        python_ok=yes
    fi
else
    # Match configure's directory-first search, including a newer python3
    # behind an older one on PATH.
    search_path=$PATH:
    while [ -n "$search_path" ]; do
        directory=${search_path%%:*}
        search_path=${search_path#*:}
        for name in python3 python3.16 python3.15 python3.14; do
            candidate=${directory:-.}/$name
            if [ -x "$candidate" ] && "$candidate" -c "$python_check" >/dev/null 2>&1; then
                PYTHON3=$candidate
                python_ok=yes
                break 2
            fi
        done
    done
fi
if [ "$python_ok" != yes ]; then
    printf ' NOT found.\n'
    printf 'Python 3.14 or newer is required to bootstrap the build. Use --with-python=PATH to select it.\n'
    exit 1
fi
# Resolve paths in the caller's directory before entering the source tree.
case "$PYTHON3" in
    /*) ;;
    *) PYTHON3=$("$PYTHON3" -c 'import sys; print(sys.executable)') ;;
esac
case "$PYTHON3" in
    *[[:space:]]*)
        printf ' Python interpreter path must not contain whitespace: %s\n' "$PYTHON3"
        exit 1 ;;
esac
printf ' found (%s).\n' "$PYTHON3"

if [ "$DIE" -ne 0 ]; then
    exit 1
fi

# Update po/admin/POTFILES.in atomically
cd "$srcdir"
printf 'Generating a fresh po/admin/POTFILES.in file..\n'
POTFILES_TMP="po/admin/POTFILES.in.tmp.$$"
trap 'rm -f "$POTFILES_TMP"' 0 1 2 15
"$PYTHON3" po/admin/generate_POTFILESin.py > "$POTFILES_TMP"
mv "$POTFILES_TMP" po/admin/POTFILES.in
trap - 0 1 2 15

# No arguments warning
if [ "$#" -eq 0 ]; then
    printf 'WARNING: I am going to run ./configure with no arguments - if you wish\n'
    printf 'to pass any to it, please specify them on the %s command line.\n' "$0"
    printf '\n'
fi

am_opt=
case "${CC:-}" in
    *xlc | *xlc\ * | *lcc | *lcc\ *) am_opt=--include-deps ;;
esac

# Libtool
if grep -Eq '^[[:space:]]*(AM_PROG_LIBTOOL|LT_INIT)' configure.ac; then
    printf 'Running: %s --force --copy...\n' "$LIBTOOLIZE"
    "$LIBTOOLIZE" --force --copy
fi

# Aclocal
printf 'Running: %s %s...\n' "$ACLOCAL" "$ACLOCAL_FLAGS"
rm -f aclocal.m4
$ACLOCAL $ACLOCAL_FLAGS

# Autoheader
if grep '^AC_CONFIG_HEADERS' configure.ac >/dev/null; then
    printf 'Running: %s...\n' "$AUTOHEADER"
    "$AUTOHEADER"
fi

# Automake
# --foreign = Do not enforce GNU standards
#             (ChangeLog, NEWS, THANKS, etc. files)
printf 'Running: %s -a --foreign %s...\n' "$AUTOMAKE" "$am_opt"
$AUTOMAKE -a --foreign $am_opt

# Autoconf
printf 'Running: %s...\n' "$AUTOCONF"
"$AUTOCONF"

# ./configure
if [ -n "${NO_CONFIGURE:-}" ]; then
    exit 0
fi

cd "$ORIGDIR"
PYTHON="$PYTHON3" "$srcdir/configure" "$@"

printf '\nNow type '\''make'\'' to compile %s.\n' "$PROJECT"
