dnl Select and verify the project C standard (ISO C11 or later).
dnl
dnl If the user supplied a -std= option in CFLAGS, that dialect is tested
dnl against the C11 requirement. Otherwise the first working candidate flag
dnl is appended to CFLAGS so configure probes and the build use it too.

AC_DEFUN([CHEROKEE_C_STANDARD],[
  AC_MSG_CHECKING([for ISO C11 compiler support])
  cherokee_c11_source='#if !defined(__STDC_VERSION__) || __STDC_VERSION__ < 201112L
#error "ISO C11 or newer is required"
#endif
int main(void) { return 0; }'
  cherokee_c11_ok=no
  cherokee_c11_user_std=no

  case " $CFLAGS " in
    *" -std="*) cherokee_c11_user_std=yes ;;
  esac

  if test "x$cherokee_c11_user_std" = "xyes"; then
    AC_COMPILE_IFELSE([AC_LANG_SOURCE([[$cherokee_c11_source]])],
      [cherokee_c11_ok=yes], [cherokee_c11_ok=no])
    if test "x$cherokee_c11_ok" != "xyes"; then
      AC_MSG_RESULT([no])
      AC_MSG_ERROR([
*** The -std= option in CFLAGS does not provide ISO C11 or newer.
*** Cherokee requires a compiler invoked in C11 mode or later. Remove or
*** update the -std= option in CFLAGS and run configure again.])
    fi
    AC_MSG_RESULT([yes (user CFLAGS)])
  else
    for cherokee_std_flag in -std=c11 -std=gnu11; do
      saved_CFLAGS="$CFLAGS"
      CFLAGS="$CFLAGS $cherokee_std_flag"
      AC_COMPILE_IFELSE([AC_LANG_SOURCE([[$cherokee_c11_source]])],
        [cherokee_c11_ok=yes],
        [cherokee_c11_ok=no])
      if test "x$cherokee_c11_ok" = "xyes"; then
        cherokee_c11_flag="$cherokee_std_flag"
        break
      fi
      CFLAGS="$saved_CFLAGS"
    done
    if test "x$cherokee_c11_ok" != "xyes"; then
      AC_MSG_RESULT([no])
      AC_MSG_ERROR([
*** This compiler cannot build Cherokee in ISO C11 mode.
*** A C11-capable C compiler (GCC or Clang) is required.])
    fi
    AC_MSG_RESULT([yes ($cherokee_c11_flag)])
  fi
])
