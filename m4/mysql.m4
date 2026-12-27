AC_DEFUN([AX_LIB_MYSQL],[
    AC_ARG_WITH([mysql],
        AS_HELP_STRING([--with-mysql@<:@=ARG@:>@],[use MySQL client library @<:@default=auto@:>@, optionally specify path to mysql_config]),
        [
        mysql_explicit="yes"
        if test "$withval" = "no"; then
            want_mysql="no"
        elif test "$withval" = "yes"; then
            want_mysql="yes"
        else
            want_mysql="yes"
            MYSQL_CONFIG="$withval"
        fi
        ],
        [want_mysql="auto"; mysql_explicit="no"]
    )

    MYSQL_CFLAGS=""
    MYSQL_LIBS=""
    MYSQL_VERSION=""
    have_mysql="no"
    mysql_fail_reason=""

    if test "x$want_mysql" != "xno"; then
        if test -z "$MYSQL_CONFIG"; then
            AC_PATH_PROG([MYSQL_CONFIG], [mysql_config], [])
            if test "x$MYSQL_CONFIG" = "xno"; then
                MYSQL_CONFIG=""
            fi
        fi

        if test -z "$MYSQL_CONFIG"; then
            mysql_fail_reason="mysql_config was not found"
        elif test ! -x "$MYSQL_CONFIG"; then
            mysql_fail_reason="mysql_config '$MYSQL_CONFIG' is not executable"
        else
            AC_MSG_CHECKING([for MySQL libraries])
            mysql_config_ok="yes"
            if ! MYSQL_CFLAGS=`"$MYSQL_CONFIG" --cflags 2>/dev/null`; then
                mysql_config_ok="no"
            fi
            if ! MYSQL_LIBS=`"$MYSQL_CONFIG" --libs 2>/dev/null`; then
                mysql_config_ok="no"
            fi
            if ! MYSQL_VERSION=`"$MYSQL_CONFIG" --version 2>/dev/null`; then
                mysql_config_ok="no"
            fi
            if test "x$mysql_config_ok" = "xyes"; then
                AC_MSG_RESULT([yes])
            else
                AC_MSG_RESULT([no])
                mysql_fail_reason="mysql_config failed to report cflags, libs or version"
            fi
        fi

        if test -z "$mysql_fail_reason"; then
            AC_MSG_CHECKING([for mysql.h and MySQL client library])
            saved_CPPFLAGS="$CPPFLAGS"
            saved_LIBS="$LIBS"
            CPPFLAGS="$CPPFLAGS $MYSQL_CFLAGS"
            LIBS="$MYSQL_LIBS $LIBS"
            AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <stddef.h>
#include <mysql.h>]], [[
                MYSQL *conn = mysql_init(NULL);
                if (conn != NULL) {
                    mysql_close(conn);
                }
            ]])], [mysql_compile_ok="yes"], [mysql_compile_ok="no"])
            CPPFLAGS="$saved_CPPFLAGS"
            LIBS="$saved_LIBS"
            AC_MSG_RESULT([$mysql_compile_ok])
            if test "x$mysql_compile_ok" != "xyes"; then
                mysql_fail_reason="MySQL headers or library did not compile and link"
            fi
        fi

        if test -z "$mysql_fail_reason"; then
            mysql_version_req=ifelse([$1], [], [], [$1])
            if test -n "$mysql_version_req"; then
                AC_MSG_CHECKING([if MySQL version is >= $mysql_version_req])
                mysql_version_parse="$MYSQL_VERSION"
                case "$mysql_version_parse" in
                    *MariaDB*)
                        mysql_version_parse=`printf '%s\n' "$mysql_version_parse" | sed -e 's/^5\.5\.5-//' -e 's/[[^0-9.]].*$//'`
                        ;;
                    *)
                        mysql_version_parse=`printf '%s\n' "$mysql_version_parse" | sed -e 's/[[^0-9.]].*$//'`
                        ;;
                esac

                mysql_version_req_major=`expr "$mysql_version_req" : '\([[0-9]][[0-9]]*\)'`
                mysql_version_req_minor=`expr "$mysql_version_req" : '[[0-9]][[0-9]]*\.\([[0-9]][[0-9]]*\)'`
                mysql_version_req_micro=`expr "$mysql_version_req" : '[[0-9]][[0-9]]*\.[[0-9]][[0-9]]*\.\([[0-9]][[0-9]]*\)'`
                if test -z "$mysql_version_req_minor"; then mysql_version_req_minor="0"; fi
                if test -z "$mysql_version_req_micro"; then mysql_version_req_micro="0"; fi
                mysql_version_req_number=`expr $mysql_version_req_major \* 1000000 + $mysql_version_req_minor \* 1000 + $mysql_version_req_micro`

                mysql_version_major=`expr "$mysql_version_parse" : '\([[0-9]][[0-9]]*\)'`
                mysql_version_minor=`expr "$mysql_version_parse" : '[[0-9]][[0-9]]*\.\([[0-9]][[0-9]]*\)'`
                mysql_version_micro=`expr "$mysql_version_parse" : '[[0-9]][[0-9]]*\.[[0-9]][[0-9]]*\.\([[0-9]][[0-9]]*\)'`
                if test -z "$mysql_version_minor"; then mysql_version_minor="0"; fi
                if test -z "$mysql_version_micro"; then mysql_version_micro="0"; fi

                if test -z "$mysql_version_major"; then
                    AC_MSG_RESULT([no])
                    mysql_fail_reason="could not parse MySQL version '$MYSQL_VERSION'"
                else
                    mysql_version_number=`expr $mysql_version_major \* 1000000 + $mysql_version_minor \* 1000 + $mysql_version_micro`
                    if test "$mysql_version_number" -ge "$mysql_version_req_number"; then
                        AC_MSG_RESULT([yes])
                    else
                        AC_MSG_RESULT([no])
                        mysql_fail_reason="MySQL version $MYSQL_VERSION is older than $mysql_version_req"
                    fi
                fi
            fi
        fi

        if test -z "$mysql_fail_reason"; then
            have_mysql="yes"
        else
            have_mysql="no"
            MYSQL_CFLAGS=""
            MYSQL_LIBS=""
            MYSQL_VERSION=""
            if test "x$mysql_explicit" = "xyes"; then
                AC_MSG_ERROR([MySQL was requested but $mysql_fail_reason])
            else
                AC_MSG_WARN([MySQL not available: $mysql_fail_reason; disabling MySQL support])
            fi
        fi
    fi

    AM_CONDITIONAL(HAVE_MYSQL, test "x$have_mysql" = "xyes")

    AC_SUBST([MYSQL_VERSION])
    AC_SUBST([MYSQL_CFLAGS])
    AC_SUBST([MYSQL_LIBS])
])
