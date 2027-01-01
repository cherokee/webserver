dnl -*- mode: m4-mode -*-
dnl Process this file with autoconf to produce a configure script.

AC_COPYRIGHT([
Copyright (C) 2001-2026 Alvaro Lopez Ortega

This program is free software; you can redistribute it and/or
modify it under the terms of version 2 of the GNU General Public
License as published by the Free Software Foundation.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program; if not, write to the Free Software
Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA 02111-1307
USA
])

dnl require autoconf 2.68
AC_PREREQ([2.71])

dnl Version
m4_define([cherokee_major_version], [1])
m4_define([cherokee_minor_version], [4])
m4_define([cherokee_micro_version], [0])
m4_define([cherokee_version], m4_format('%s.%s.%s', cherokee_major_version, cherokee_minor_version, cherokee_micro_version))

dnl Init autoconf and automake
AC_INIT([cherokee],[cherokee_version],[https://github.com/cherokee/webserver/issues],[cherokee])
AC_CONFIG_SRCDIR([cherokee/server.c])
AC_CONFIG_MACRO_DIR([m4])

# Collect repeated --enable-static-module options before configure's
# canonical host detection or option loop can replace the positional
# parameters.
cherokee_static_module_values=""
cherokee_static_module_bare="no"
for ac_orig_arg in "$@"; do
  case "$ac_orig_arg" in
    --enable-static-module=*)
      cherokee_static_module_values="$cherokee_static_module_values ${ac_orig_arg#--enable-static-module=}"
      ;;
    --enable-static-module)
      cherokee_static_module_bare="yes"
      ;;
  esac
done

AC_USE_SYSTEM_EXTENSIONS
AM_INIT_AUTOMAKE([foreign no-define])

dnl Define version
AC_DEFINE(PACKAGE_MAJOR_VERSION, "cherokee_major_version", [Version string])
AC_DEFINE(PACKAGE_MINOR_VERSION, "cherokee_minor_version", [Version string])
AC_DEFINE(PACKAGE_MICRO_VERSION, "cherokee_micro_version", [Version string])

PACKAGE_MAJOR_VERSION="cherokee_major_version"
PACKAGE_MINOR_VERSION="cherokee_minor_version"
PACKAGE_MICRO_VERSION="cherokee_micro_version"
AC_SUBST(PACKAGE_MAJOR_VERSION)
AC_SUBST(PACKAGE_MINOR_VERSION)
AC_SUBST(PACKAGE_MICRO_VERSION)

dnl Define library soname
CHEROKEE_AGE=0
CHEROKEE_CURRENT=1
CHEROKEE_REVISION=0
AC_SUBST(CHEROKEE_AGE)
AC_SUBST(CHEROKEE_CURRENT)
AC_SUBST(CHEROKEE_REVISION)

cherokee_config_args_escaped=$(printf '%s' "$ac_configure_args" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' | tr '\n' ' ')
AC_DEFINE_UNQUOTED([CHEROKEE_CONFIG_ARGS], ["$cherokee_config_args_escaped"], [configure arguments])

dnl Beta version
AC_ARG_ENABLE(beta, AS_HELP_STRING([--enable-beta],[Enable beta development]),
		    is_beta="$enableval", is_beta="no")

if test x"$is_beta" = "xyes"; then
  dnl Figure revision
  if test -n "$SOURCE_DATE_EPOCH"; then
    today=`date -u -d "@$SOURCE_DATE_EPOCH" +'%Y%m%d' 2>/dev/null || date -u -r "$SOURCE_DATE_EPOCH" +'%Y%m%d' 2>/dev/null || date -u +'%Y%m%d'`
  else
    today=`date -u +'%Y%m%d'`
  fi

  git_hash=""
  if test -d "$srcdir/.git" || test -f "$srcdir/.git"; then
    if command -v git >/dev/null 2>&1; then
      git_hash=`git -C "$srcdir" log -1 --pretty=format:%h 2>/dev/null`
    fi
  fi
  if test -z "$git_hash"; then
    git_hash="nogit"
  fi

  PACKAGE_PATCH_VERSION="b${today}_${git_hash}"

  dnl Redefine version
  PACKAGE_VERSION="$PACKAGE_MAJOR_VERSION.$PACKAGE_MINOR_VERSION.$PACKAGE_MICRO_VERSION$PACKAGE_PATCH_VERSION"
  AC_DEFINE_UNQUOTED(PACKAGE_VERSION, "${PACKAGE_VERSION}", [Package version])
else
  PACKAGE_PATCH_VERSION=""
fi

dnl Path version
VERSION="$PACKAGE_VERSION"
AC_SUBST(PACKAGE_PATCH_VERSION)
AC_DEFINE_UNQUOTED(PACKAGE_PATCH_VERSION, "${PACKAGE_PATCH_VERSION}", [Version string])

dnl Initial CFLAGS
AC_MSG_CHECKING(initial CFLAGS)
AC_MSG_RESULT($CFLAGS)

m4_ifdef([AM_SILENT_RULES],[AM_SILENT_RULES([yes])])

dnl Check for CPU / vendor / OS
AC_CANONICAL_HOST

os_string="UNIX"
so_suffix=so
mod_suffix=$so_suffix

AC_MSG_CHECKING([host platform characteristics])
	case "$host" in
	*-*-linux*)
          libdl="-ldl"
          ;;
	*-*-solaris*)
	     AC_DEFINE(SOLARIS, 1, [It is Solaris])
		setenv_is_threadsafe="yes"
          libdl="-ldl"
          ;;
	*-*-hpux*)
          libdl="-ldl"
          ;;
	*-*-aix*)
          libdl="-ldl"
	     ;;
     *-*-irix6*)
          AC_DEFINE(IRIX, 1, [It is SGI Irix])
          setenv_is_threadsafe="yes"
          libdl="-ldl"
          ;;
	*-*-*freebsd*|*-*-*openbsd*|*-*-*netbsd*|*-*-*dragonfly*)
          libdl=
          ;;
	*-*-darwin*)
		so_suffix=dylib
		mod_suffix=so
          libdl="-ldl"
          ;;
	*)
		AC_MSG_WARN([*** Please add $host to configure.ac checks!])
          libdl="-ldl"
          ;;
esac
AC_MSG_RESULT(ok)

AC_MSG_CHECKING([L2 cache line size])
case "$host_cpu" in
	i386|i486)
		CPU_CACHE_LINE=32
	;;
	i586|i686)
		CPU_CACHE_LINE=64
	;;
	i786)
		CPU_CACHE_LINE=128
	;;
	athlon)
		CPU_CACHE_LINE=64
	;;
	x86_64)
		CPU_CACHE_LINE=64
	;;
	sparc*)
		CPU_CACHE_LINE=64
	;;
	powerpc)
		CPU_CACHE_LINE=128
	;;
	*)
		CPU_CACHE_LINE=128
	;;
esac
AC_DEFINE_UNQUOTED(CPU_CACHE_LINE, $CPU_CACHE_LINE, [L2 cache line size])
AC_MSG_RESULT($CPU_CACHE_LINE)

dnl
dnl OS string
dnl
AC_ARG_ENABLE(os_string, AS_HELP_STRING([--enable-os-string=STR],[Set a customized OS type string]), [os_string="$enableval"])
AC_DEFINE_UNQUOTED(OS_TYPE, "${os_string}", [OS type])

dnl
dnl Tracing
dnl
AC_ARG_ENABLE(trace, AS_HELP_STRING([--enable-trace],[Enable trace facility]),
   [enable_trace="$enableval"], [enable_trace="no"])
if test x"$enable_trace" = "xyes"; then
  AC_DEFINE(TRACE_ENABLED, 1, [Trace facility])
fi

dnl
dnl Backtraces
dnl
AC_ARG_ENABLE(backtraces, AS_HELP_STRING([--enable-backtraces],[Enable backtraces on error]),
   [enable_backtraces="$enableval"], [enable_backtraces="no"])
if test x"$enable_backtraces" = "xyes"; then
  have_backtrace=no
  AC_CHECK_HEADER([execinfo.h], [
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <execinfo.h>]], [[
        void *bt[1];
        backtrace(bt, 1);
    ]])], [have_backtrace=yes], [have_backtrace=no])
  ], [have_backtrace=no])
  if test x"$have_backtrace" = "xyes"; then
    AC_DEFINE(BACKTRACES_ENABLED, 1, [Backtracing facility])
  else
    AC_MSG_ERROR([--enable-backtraces was requested but execinfo.h or backtrace() is not available])
  fi
fi

dnl
dnl Dynamic library loading library
dnl
RT_LIBS=""
PKG_REQUIRES_PRIVATE=""
AC_SUBST([RT_LIBS])
AC_SUBST([PKG_REQUIRES_PRIVATE])
AC_SUBST([LIBDL], ["$libdl"])
LIBS="$LIBS $libdl"
AC_DEFINE_UNQUOTED(SO_SUFFIX, "${so_suffix}", [Dynamic loading libraries extension])
AC_DEFINE_UNQUOTED(MOD_SUFFIX, "${mod_suffix}", [Dynamic modules extension])

dnl
dnl Libtool options
dnl
LIBTOOL_EXPORT_OPTIONS=
AC_SUBST(LIBTOOL_EXPORT_OPTIONS)

dnl Set the Version
AM_MAINTAINER_MODE

AC_CONFIG_HEADERS(config.h)
AC_SUBST(VERSION)

dnl Paths
AC_PROG_CC
CHEROKEE_C_STANDARD
AM_PROG_AR
AC_PROG_INSTALL
AC_PROG_MAKE_SET
AC_PROG_LN_S
PKG_PROG_PKG_CONFIG
LT_INIT(dlopen)

AC_PATH_PROG(cherokeepath, cherokee)

AC_C_CONST
AC_C_BIGENDIAN
AC_C_INLINE
if test "$ac_cv_c_inline" != no; then
  AC_DEFINE(HAVE_INLINE, 1, [Compile supports inline])
fi

dnl
dnl Check for headers
dnl
AC_HEADER_DIRENT
AC_HEADER_SYS_WAIT

AC_CHECK_HEADERS(endian.h machine/endian.h sys/machine.h sys/endian.h sys/isa_defs.h sys/utsname.h sys/poll.h poll.h )
AC_CHECK_HEADERS(sys/socket.h sys/un.h netinet/in.h arpa/inet.h netinet/tcp.h sys/ioctl.h fcntl.h sys/ofcntl.h sys/time.h)
AC_CHECK_HEADERS(sys/resource.h resource.h unistd.h syslog.h stdint.h inttypes.h error.h pwd.h sys/uio.h)
AC_CHECK_HEADERS(pthread.h netdb.h stdarg.h sys/filio.h sys/varargs.h sys/select.h sys/mman.h grp.h)
AC_CHECK_HEADERS(sched.h execinfo.h)
AC_CHECK_HEADERS(fenv.h float.h libintl.h limits.h locale.h stddef.h stdlib.h string.h strings.h sys/param.h wchar.h wctype.h)

AC_SYS_LARGEFILE

AC_CHECK_HEADER_STDBOOL
AC_TYPE_UID_T
AC_TYPE_INT16_T
AC_TYPE_INT32_T
AC_TYPE_OFF_T
AC_TYPE_SIZE_T
AC_TYPE_PID_T
AC_C_RESTRICT
AC_TYPE_SSIZE_T
AC_TYPE_UINT16_T
AC_TYPE_UINT32_T
AC_TYPE_UINT64_T
AC_TYPE_UINT8_T
AC_CHECK_TYPES([ino_t, loff_t, offset_t], [], [], [[#include <sys/types.h>]])
AC_CHECK_TYPES([wchar_t], [], [], [[#include <stddef.h>]])

AC_CHECK_SIZEOF(int)
AC_CHECK_SIZEOF(long)
AC_CHECK_SIZEOF(unsigned int)
AC_CHECK_SIZEOF(unsigned long)
AC_CHECK_SIZEOF(unsigned long long)
AC_CHECK_SIZEOF(off_t)
AC_CHECK_SIZEOF(size_t)
AC_CHECK_SIZEOF(time_t)

AC_CHECK_FUNCS(dup2 fork ftruncate getcwd gettimeofday inet_ntoa gmtime gmtime_r localtime localtime_r getrlimit getdtablesize malloc memset mkdir readdir readdir_r flockfile funlockfile backtrace munmap pathconf pread pstat_getdynamic realloc realpath rmdir strchr strcspn strdup strncasecmp strpbrk strrchr strspn strnstr strstr strtol strtoul random srandom srandomdev)

FW_CHECK_PWD
FW_CHECK_GRP

AC_CHECK_MEMBER(struct tm.tm_gmtoff,
                AC_DEFINE([HAVE_STRUCT_TM_GMTOFF],[1],[gmtoff in struct tm]),,[#include <time.h>])

AH_BOTTOM([
/* Give us an unsigned 32-bit data type. */
#if SIZEOF_UNSIGNED_LONG==4
#define UWORD32 unsigned long
#elif SIZEOF_UNSIGNED_INT==4
#define UWORD32 unsigned int
#else
#error I do not know what to use for a UWORD32.
#endif
])


dnl Find socket() and its libraries
AC_SEARCH_LIBS([socket], [socket inet], [], [
	AC_CHECK_LIB([nsl_s], [socket])
	AC_CHECK_LIB([nsl], [socket])
	AC_CHECK_LIB([gen], [socket])
])

AC_SEARCH_LIBS(accept, socket)
AC_SEARCH_LIBS(bind, socket)
AC_SEARCH_LIBS(listen, socket)
AC_SEARCH_LIBS(setsockopt, socket)

dnl
dnl Check for fd events inspect functions
dnl
AC_CHECK_FUNC(poll, have_poll=yes)
AC_CHECK_FUNC(kqueue, have_kqueue=yes)
AC_CHECK_FUNC(select, have_select=yes)

dnl
dnl Epoll
dnl
AC_CHECK_HEADER(sys/epoll.h, have_epoll_include=yes, have_epoll_include=no)

AC_ARG_ENABLE(epoll, AS_HELP_STRING([--disable-epoll],[Disable epoll() support]),
		    wants_epoll="$enableval", wants_epoll="yes")

have_epoll=no
if test "x$have_epoll_include" = "xyes" && test "x$wants_epoll" = "xyes"; then
 	AC_MSG_CHECKING(for epoll system call)

     AC_RUN_IFELSE([AC_LANG_SOURCE([
		#include <stdint.h>
		#include <stdlib.h>
		#include <sys/param.h>
		#include <sys/types.h>
		#include <sys/syscall.h>
		#include <sys/epoll.h>
		#include <unistd.h>

		int epoll_create (int size) {
	        return (syscall(__NR_epoll_create, size));
		}

		int main (int argc, char **argv) {
	        int epfd;
	        epfd = epoll_create(256);
	    	   exit (epfd == -1 ? 1 : 0);
		}
	])],
	have_epoll=yes,
	have_epoll=no,
	have_epoll=yes)
	AC_MSG_RESULT($have_epoll)
fi

dnl
dnl Solaris 10: Event ports
dnl
AC_CHECK_HEADER(port.h, have_port_include=yes, have_port_include=no)

have_port=no
if test "x$have_port_include" = "xyes"; then
    	AC_MSG_CHECKING(for event ports support)

     AC_RUN_IFELSE([AC_LANG_SOURCE([
		#include <stdint.h>
		#include <stdlib.h>
		#include <unistd.h>
		#include <port.h>

		int main (int argc, char **argv) {
	        int port;
		   port = port_create();
	    	   exit (port < 0 ? 1 : 0);
		}
	])],
	have_port=yes,
	have_port=no,
	have_port=cross)
	AC_MSG_RESULT($have_port)
fi



if test "$have_epoll" = yes; then
	AC_DEFINE(HAVE_EPOLL, 1, [Have epoll])
fi
AM_CONDITIONAL(COMPILE_EPOLL, test x"$have_epoll" = "xyes")

if test "$have_kqueue" = yes; then
	AC_DEFINE(HAVE_KQUEUE, 1, [Have kqueue])
fi
AM_CONDITIONAL(COMPILE_KQUEUE, test x"$have_kqueue" = "xyes")

if test "$have_port" = yes; then
	AC_DEFINE(HAVE_PORT, 1, [Have event ports])
fi
AM_CONDITIONAL(COMPILE_PORT, test x"$have_port" = "xyes")

if test "$have_poll" = yes; then
	AC_DEFINE(HAVE_POLL, 1, [Have poll])
fi
AM_CONDITIONAL(COMPILE_POLL, test x"$have_poll" = "xyes")

if test "$have_select" = yes; then
     AC_DEFINE(HAVE_SELECT, 1, [Have select])
fi
AM_CONDITIONAL(COMPILE_SELECT, test x"$have_select" = "xyes")

dnl
dnl Check for inet_pton.  We have our own, but on Solaris the version in
dnl libresolv is more lenient in ways that Solaris's internal DNS resolution
dnl code requires, so if we use our own *and* link with libresolv (which may
dnl be forced by Perl) DNS resolution fails.
dnl
AC_SEARCH_LIBS(inet_pton, [socket nsl resolv])
AC_CHECK_FUNCS(inet_pton inet_ntop inet_addr)

AC_SEARCH_LIBS(gethostbyname, [socket nsl resolv])
AC_CHECK_FUNCS(gethostbyname gethostbyname_r)

AC_CHECK_FUNCS(gethostname uname)

dnl
dnl Check for inet_addr
dnl
AC_SEARCH_LIBS(inet_addr, xnet)

dnl
dnl TCP_CORK
dnl
HYDRA_TCP_CORK
HYDRA_TCP_NOPUSH

dnl
dnl Check for GNU getopt_long()
dnl
have_getopt_long=no
AC_CHECK_HEADER([getopt.h], [
  AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <getopt.h>
#include <stddef.h>]], [[
      struct option opts[] = { { "help", no_argument, NULL, 'h' }, { NULL, 0, NULL, 0 } };
      (void) getopt_long(0, NULL, "h", opts, NULL);
      (void) getopt_long_only(0, NULL, "h", opts, NULL);
  ]])], [have_getopt_long="yes"], [have_getopt_long="no"])
])
if test "x$have_getopt_long" = "xyes"; then
  AC_DEFINE([HAVE_GETOPT_LONG], [1], [Define if the system provides getopt_long])
fi
AM_CONDITIONAL(HAVE_GETOPT_LONG, test "x$have_getopt_long" = "xyes")


dnl
dnl Pthread
dnl
with_pthread="yes"
have_pthread="no"
PTHREAD_CFLAGS=""
PTHREAD_LIBS=""
AC_ARG_ENABLE(pthread, AS_HELP_STRING([--disable-pthread],[Disable threading support]),
		    with_pthread="$enableval", with_pthread="yes")

AM_CONDITIONAL(USE_PTHREAD, test "x$with_pthread" = "xyes")
if test "x$with_pthread" = "xyes"
then
	dnl
     dnl Basic checkings (c&p'ed from squid)
	dnl
	AC_MSG_CHECKING([for special a pthread case])

	oldcflags="$CFLAGS"
     CFLAGS="$CFLAGS -D_REENTRANT"
	PTHREAD_CFLAGS="-D_REENTRANT"

	case "$host" in
    	   i386-unknown-freebsd*)
           if test "$GCC" = "yes" ; then
              if test -z "$PRESET_LDFLAGS"; then
                PTHREAD_LIBS="-pthread"
			 have_pthread="yes"
              fi
           fi
		 AC_MSG_RESULT([-pthread])
           ;;
       *-solaris2.*)
           if test "$GCC" = "yes" ; then
              CFLAGS="$CFLAGS -pthreads"
              PTHREAD_CFLAGS="-pthreads"
		    AC_MSG_RESULT([-pthreads])
           else
              CFLAGS="$CFLAGS -mt"
              PTHREAD_CFLAGS="-mt"
		    AC_MSG_RESULT([-mt])
           fi
	      have_pthread="yes"
           ;;
	  *)
		 AC_MSG_RESULT([no])
 		 ;;
     esac

	if test "$have_pthread" != "yes"; then
        AC_CHECK_LIB(pthread, main, have_pthread=yes, have_pthread=no)
	   if test "$have_pthread" = "yes"; then
	   	 PTHREAD_LIBS="-lpthread"
	   fi
     fi

	dnl
	dnl More detailed checks on the pthread support
	dnl
	AC_MSG_CHECKING([for pthread_rwlock_t support])

	have_pthread_rwlock_t=yes
	AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <pthread.h>]], [[pthread_rwlock_t rwlock; pthread_rwlock_init( &rwlock, NULL);]])],[compiled=yes],[compiled=no])

	if test "$compiled" = "yes"; then
	   	AC_MSG_RESULT([ok])
	else
	     dnl Didn't find rwlock_t.
	     dnl Try defining _XOPEN_SOURCE=500
	     dnl
		oldcflags2="$CFLAGS"
		CFLAGS="$CFLAGS -D_XOPEN_SOURCE=500"

		AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <pthread.h>]], [[pthread_rwlock_t rwlock; pthread_rwlock_init( &rwlock, NULL);]])],[compiled=yes],[compiled=no])

		if test "$compiled" = "yes"; then
		    AC_MSG_RESULT([-D_XOPEN_SOURCE=500])
		    PTHREAD_CFLAGS="-D_XOPEN_SOURCE=500"
		else
		    have_pthread_rwlock_t=no
		    AC_MSG_RESULT([no])
		fi

		CFLAGS="$oldcflags2"
	fi

	if test "$have_pthread_rwlock_t" = "yes"; then
		AC_DEFINE(HAVE_PTHREAD_RWLOCK_T, 1, [Define if your pthread library includes pthread_rwlock_t])
	else
		AC_MSG_ERROR([pthread_rwlock_t support missing])
	fi

	AC_CHECK_FUNC(pthread_attr_setschedpolicy, have_pthread_attr_setschedpolicy=yes)
	if test x"$have_pthread_attr_setschedpolicy" = "xyes"; then
	     AC_DEFINE(HAVE_PTHREAD_SETSCHEDPOLICY, 1, [Pthread support pthread_attr_setschedpolicy])
	fi

	save_LIBS="$LIBS"
	LIBS="$LIBS $PTHREAD_LIBS"

	AC_CHECK_FUNCS(pthread_mutexattr_settype pthread_mutexattr_setkind_np)

	dnl
	dnl Yield
	dnl
	AC_CHECK_FUNCS(sched_yield, , [
	   AC_CHECK_LIB(rt, sched_yield, [
	       AC_DEFINE(HAVE_SCHED_YIELD)
		  PTHREAD_LIBS="$PTHREAD_LIBS -lrt"
	   ],[
	       AC_CHECK_LIB(posix4, sched_yield, [
		  AC_DEFINE(HAVE_SCHED_YIELD)
      	  PTHREAD_LIBS="$PTHREAD_LIBS -lposix4"
   	   ])])
     ])

	LIBS="$save_LIBS"
	CFLAGS="$oldcflags"
fi

AC_SUBST(PTHREAD_CFLAGS)
AC_SUBST(PTHREAD_LIBS)
if test "$have_pthread" = "yes"; then
	AC_DEFINE(HAVE_PTHREAD, 1, [Have pthread support])
fi


dnl
dnl Is setenv() threadsafe?
dnl
if test "$setenv_is_threadsafe" = "yes"; then
AC_DEFINE(SETENV_IS_THREADSAFE, 1, [setenv function is thread safe])
fi

dnl
dnl Check for vsyslog
dnl
AC_CHECK_FUNCS(syslog vsyslog strsep strcasestr memmove strerror bcopy strlcat)

dnl
dnl Check for Glib (usually Linux)
dnl
AC_PREPROC_IFELSE([AC_LANG_SOURCE([
#include <features.h>
#ifndef __GLIBC__
    chokeme
#endif
])], [
    AC_DEFINE([HAVE_GLIBC], [1], [Define to 1 if you have glibc.])
])

dnl
dnl Does this platform require array notation to assign to a va_list?
dnl If cross-compiling, we assume va_list is "normal".  If this breaks
dnl you, set ac_cv_valistisarray=true and maybe define HAVE_VA_LIST_AS_ARRAY
dnl also just to be sure.
dnl
AC_MSG_CHECKING(whether va_list assignments need array notation)
AC_CACHE_VAL(ac_cv_valistisarray,
        [AC_RUN_IFELSE([AC_LANG_SOURCE([[#include <stdlib.h>
		     #include <stdarg.h>
		     void foo(int i, ...) {
			va_list ap1, ap2;
			va_start(ap1, i);
			ap2 = ap1;
			if (va_arg(ap2, int) != 123 || va_arg(ap1, int) != 123) { exit(1); }
			va_end(ap1); va_end(ap2);
		     }
		     int main()
		     { foo(0, 123); return(0); }]])],[ac_cv_valistisarray=false],[ac_cv_valistisarray=true],[ac_cv_valistisarray=false])])

if test "$ac_cv_valistisarray" = true ; then
	AC_DEFINE(HAVE_VA_LIST_AS_ARRAY,,[va_list works copying an array])
	AC_MSG_RESULT(yes)
else
	AC_MSG_RESULT(no)
fi


dnl
dnl Check if the global variable `timezone' exists. If so, define
dnl HAVE_INT_TIMEZONE.
dnl
AC_STRUCT_TIMEZONE

AC_MSG_CHECKING(for global timezone)
AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <time.h>]], [[int res; res = timezone / 60;]])],[AC_MSG_RESULT(yes)
AC_DEFINE(HAVE_INT_TIMEZONE,, [Set to 1 if you have the global variable timezone])],[AC_MSG_RESULT(no)])


dnl
dnl Check for RTDL constants (from Haskell code)
dnl
dnl ** check for libdl & RTLD_NEXT
dnl ** sometimes RTLD_NEXT is hidden in #ifdefs we really don't wan to set
AC_MSG_CHECKING(for RTLD_NEXT from dlfcn.h)
AC_EGREP_CPP(yes,
[
 #include <dlfcn.h>
 #ifdef RTLD_NEXT
        yes
 #endif
], [
  AC_MSG_RESULT(yes)
  AC_DEFINE(HAVE_RTLDNEXT,,[Have RTDL_NEXT])
  HaveRtldNext=YES
], [
  AC_MSG_RESULT(no)
  HaveRtldNext=NO
  ])
AC_SUBST(HaveRtldNext)

dnl ** RTLD_LOCAL isn't available on cygwin or openbsd
AC_MSG_CHECKING(for RTLD_LOCAL from dlfcn.h)
AC_EGREP_CPP(yes,
[
 #include <dlfcn.h>
 #ifdef RTLD_LOCAL
        yes
 #endif
], [
  AC_MSG_RESULT(yes)
  AC_DEFINE(HAVE_RTLDLOCAL,,[Have RTDL_LOCAL])
  HaveRtldLocal=YES
], [
  AC_MSG_RESULT(no)
  HaveRtldLocal=NO
  ])
AC_SUBST(HaveRtldLocal)

dnl ** RTLD_GLOBAL isn't available on openbsd
AC_MSG_CHECKING(for RTLD_GLOBAL from dlfcn.h)
AC_EGREP_CPP(yes,
[
 #include <dlfcn.h>
 #ifdef RTLD_GLOBAL
        yes
 #endif
], [
  AC_MSG_RESULT(yes)
  AC_DEFINE(HAVE_RTLDGLOBAL,,[Have RTDL_GLOBAL])
  HaveRtldGlobal=YES
], [
  AC_MSG_RESULT(no)
  HaveRtldGlobal=NO
  ])
AC_SUBST(HaveRtldGlobal)

dnl ** RTLD_NOW isn't available on openbsd
AC_MSG_CHECKING(for RTLD_NOW from dlfcn.h)
AC_EGREP_CPP(yes,
[
 #include <dlfcn.h>
 #ifdef RTLD_NOW
        yes
 #endif
], [
  AC_MSG_RESULT(yes)
  AC_DEFINE(HAVE_RTLDNOW,,[Have RTDL_NOW])
  HaveRtldNow=YES
], [
  AC_MSG_RESULT(no)
  HaveRtldNow=NO
  ])
AC_SUBST(HaveRtldNow)


dnl
dnl Check of off64_t
dnl
AC_CACHE_CHECK([for off64_t],samba_cv_HAVE_OFF64_T,[
AC_RUN_IFELSE([AC_LANG_SOURCE([[
#if defined(HAVE_UNISTD_H)
#include <unistd.h>
#endif
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
int main(void) { struct stat64 st; off64_t s; if (sizeof(off_t) == sizeof(off64_t)) exit(1); exit((lstat64("/dev/null", &st)==0)?0:1); }]])],[samba_cv_HAVE_OFF64_T=yes],[samba_cv_HAVE_OFF64_T=no],[samba_cv_HAVE_OFF64_T=cross])])
if test x"$samba_cv_HAVE_OFF64_T" = x"yes"; then
    AC_DEFINE(HAVE_OFF64_T,1,[Whether off64_t is available])
fi


dnl
dnl SYSV Semaphores
dnl
AC_CHECK_HEADER(sys/sem.h, sysv_sem=yes, sysv_sem=no)

if test "x$sysv_sem" = "xyes"; then
   AC_CHECK_FUNC(semget, , sysv_sem=no)
   AC_CHECK_FUNC(semop, , sysv_sem=no)
   AC_CHECK_FUNC(semctl, , sysv_sem=no)
fi

if test "x$sysv_sem" = xyes; then
   AC_DEFINE(HAVE_SYSV_SEMAPHORES, 1, [Define to 1 to use SYSV semaphores])
fi
AM_CONDITIONAL(USE_SYSV_SEMAPHORES, test "x$sysv_sem" = xyes)

dnl union semun
dnl
AC_MSG_CHECKING([for union semun])
AC_CACHE_VAL(ac_cv_struct_semun, [
   AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[
	   #include <sys/types.h>
	   #include <sys/ipc.h>
	   #include <sys/sem.h>;
     ]], [[
	   union semun semdat;
	]])],[ac_cv_struct_semun=yes],[ac_cv_struct_semun=no
     ])
])
AC_MSG_RESULT($ac_cv_struct_semun)
if test "$ac_cv_struct_semun" = "yes"; then
	AC_DEFINE(HAVE_SEMUN, 1, [Define if sys/sem.h defines struct semun])
fi


# From sendfile_samba.m4
SENDFILE_CHECK

# readdir_r() signature
AC_MSG_CHECKING([for readdir_r])
if test -z "$ac_cv_readdir_args"; then
    AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[
#include <sys/types.h>
#include <dirent.h>
    ]], [[
    struct dirent dir, *dirp;
    DIR *mydir;
    dirp = readdir_r(mydir, &dir);
    ]])],[ac_cv_readdir_args=2],[])
fi
if test -z "$ac_cv_readdir_args"; then
    AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[
#include <sys/types.h>
#include <dirent.h>
    ]], [[
        struct dirent dir, *dirp;
        DIR *mydir;
        int rc;
        rc = readdir_r(mydir, &dir, &dirp);
    ]])],[ac_cv_readdir_args=3],[])
fi
AC_ARG_ENABLE([readdir_r],
              AS_HELP_STRING([--disable-readdir_r],[disable readdir_r usage]),
              [want_readdir_r="$enableval"], [want_readdir_r="yes"])
if test "x$want_readdir_r" != "xyes"; then
    AC_MSG_RESULT(disabled)
elif test -z "$ac_cv_readdir_args"; then
    AC_MSG_RESULT(no)
else
    if test "$ac_cv_readdir_args" = 2; then
        AC_DEFINE(HAVE_READDIR_R_2, 1, [readdir_r takes 2 arguments])
    elif test "$ac_cv_readdir_args" = 3; then
        AC_DEFINE(HAVE_READDIR_R_3, 1, [readdir_r takes 3 arguments])
    fi
    AC_MSG_RESULT([$ac_cv_readdir_args arguments])
fi


dnl
dnl IPv6 Support
dnl I got this mostly from Apache's tests
dnl

AC_ARG_ENABLE(ipv6,
  AS_HELP_STRING([--disable-ipv6],[Disable IPv6 support]),
  [ if test "$enableval" = "no"; then
       disabled_ipv6=1
    fi ],
  [ disabled_ipv6=0 ] )

AC_SEARCH_LIBS(getaddrinfo, socket inet6)
AC_SEARCH_LIBS(getnameinfo, socket inet6)
AC_SEARCH_LIBS(gai_strerror, socket inet6)
AC_CHECK_FUNC(gai_strerror)

APR_CHECK_WORKING_GETADDRINFO
APR_CHECK_WORKING_GETNAMEINFO

AC_ACME_SOCKADDR_UN
AC_ACME_SOCKADDR_IN6

AC_MSG_CHECKING(if the system supports IPv6)
have_ipv6="no"

if test "$disabled_ipv6" = 1; then
    AC_MSG_RESULT([no -- disabled by user])
else
    if test "x$ac_cv_acme_sockaddr_in6" = "xyes"; then
        if test "x$ac_cv_working_getaddrinfo" = "xyes"; then
            if test "x$ac_cv_working_getnameinfo" = "xyes"; then
                have_ipv6="yes"
                AC_MSG_RESULT([yes])
 		      AC_DEFINE(HAVE_IPV6, 1, [Define if you have IPv6 support.])
            else
                AC_MSG_RESULT([no -- no getnameinfo])
            fi
        else
            AC_MSG_RESULT([no -- no working getaddrinfo])
        fi
    else
        AC_MSG_RESULT([no -- no sockaddr_in6])
    fi
fi

dnl
dnl Test whether SO_RCVTIMEO is broken
dnl
AC_CACHE_CHECK([whether setsockopt(SO_RCVTIMEO) is broken],
  ac_cv_so_rcvtimeo_broken, [dnl
    AC_RUN_IFELSE([AC_LANG_SOURCE([[
#if defined(HAVE_SYS_TYPES_H)
#include <sys/types.h>
#endif

#if defined(HAVE_SYS_SOCKET_H)
#include <sys/socket.h>
#endif

#if defined(HAVE_SYS_TIME_H)
#include <sys/time.h>
#endif

int main(void) {
        int fd;
        int ret;
        struct timeval new_tv;

        /* Open the socket (INET/TCP).*/
        fd = socket(AF_INET, SOCK_STREAM, 0);

        /* set the timeout for the incoming queue */
        /* 1 second for example */
        new_tv.tv_sec = 1;
        new_tv.tv_usec = 0;

        ret = setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &new_tv, sizeof(new_tv));
        return ret;
}
]])],[ac_cv_so_rcvtimeo_broken=no],[ac_cv_so_rcvtimeo_broken=yes],[ac_cv_so_rcvtimeo_broken=cross])])
if test x"$ac_cv_so_rcvtimeo_broken" = x"yes"; then
  AC_DEFINE(HAVE_BROKEN_SO_RCVTIMEO, 1, [Define if setsockopt(SO_RCVTIMEO) is broken])
fi


dnl
dnl Look for socklen_t
dnl
AC_MSG_CHECKING([for socklen_t])
AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <sys/types.h>
  #include <sys/socket.h>]], [[socklen_t len = 42; return 0;]])],[ac_cv_type_socklen_t=yes],[ac_cv_type_socklen_t=no
])

if test $ac_cv_type_socklen_t != yes; then
  AC_DEFINE(socklen_t, int, [Substitute for socklen_t])
  AC_MSG_RESULT(int)
else
  AC_MSG_RESULT(yes)
fi

dnl
dnl Check of __func__ and co..
dnl
AC_MSG_CHECKING([whether our compiler supports __func__])
AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[]], [[const char *cp = __func__;]],
 AC_MSG_RESULT([yes]),
 AC_MSG_RESULT([no])
 AC_MSG_CHECKING([whether our compiler supports __FUNCTION__])
 AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[]], [[const char *cp = __FUNCTION__;]])],[AC_MSG_RESULT(yes)
   AC_DEFINE(__func__, __FUNCTION__,
         Define to appropriate substitue if compiler doesnt have __func__)],[AC_MSG_RESULT(no)
   AC_DEFINE(__func__, __FILE__,
         Define to appropriate substitue if compiler doesnt have __func__)]))])


dnl
dnl Temporal directory
dnl
tmpdir=""
AC_ARG_WITH([tmpdir], AS_HELP_STRING([--with-tmpdir=DIR],[default directory for temporary files]),
            [with_tmpdir="$withval"], [with_tmpdir=""])
AC_ARG_ENABLE([tmpdir], AS_HELP_STRING([--enable-tmpdir=DIR],[deprecated alias for --with-tmpdir=DIR]),
              [enable_tmpdir="$enableval"], [enable_tmpdir=""])

if test -n "$with_tmpdir"; then
  case "$with_tmpdir" in
    no) AC_MSG_ERROR([--with-tmpdir=no is not supported; pass an existing directory or omit the option]) ;;
    yes) AC_MSG_ERROR([--with-tmpdir requires a directory argument]) ;;
    *) tmpdir="$with_tmpdir" ;;
  esac
fi
if test -n "$enable_tmpdir"; then
  AC_MSG_WARN([--enable-tmpdir is deprecated; use --with-tmpdir=DIR])
  case "$enable_tmpdir" in
    no) AC_MSG_ERROR([--enable-tmpdir=no is not supported; pass an existing directory or omit the option]) ;;
    yes) AC_MSG_ERROR([--enable-tmpdir requires a directory argument; use --with-tmpdir=DIR]) ;;
    *) if test -z "$tmpdir"; then tmpdir="$enable_tmpdir"; else AC_MSG_ERROR([specify either --with-tmpdir or --enable-tmpdir, not both]) ; fi ;;
  esac
fi

AC_MSG_CHECKING([directory to use for temporary files])
if test -z "$tmpdir"; then
  if test -n "$TMPDIR"; then
    tmpdir="$TMPDIR"
  elif test -n "$TMP"; then
    tmpdir="$TMP"
  elif test -n "$TEMP"; then
    tmpdir="$TEMP"
  elif test -d "c:/"; then
    tmpdir="c:/"
  else
    tmpdir="/tmp"
  fi
fi

if test ! -d "$tmpdir"; then
  AC_MSG_ERROR([temporary directory '$tmpdir' does not exist])
fi

dnl Handle MacOS X messy tmp dirs
case "$tmpdir" in
  /var/folders*)
     tmpdir='/tmp'
	;;
esac
if test ! -d "$tmpdir"; then
  AC_MSG_ERROR([temporary directory '$tmpdir' does not exist])
fi

AC_MSG_RESULT([$tmpdir])
tmpdir_escaped=$(printf '%s' "$tmpdir" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')
AC_DEFINE_UNQUOTED(TMPDIR, ["$tmpdir_escaped"], [Temporal directory])


dnl
dnl Check for pcre library
dnl
have_pcre="built-in"
PCRE_CFLAGS=""
PCRE_LIBS=""

AC_ARG_ENABLE(internal_pcre,
		    AS_HELP_STRING([--enable-internal-pcre],[Enable internal PCRE]),
		    use_internal_pcre="$enableval", use_internal_pcre="no")

if test "x$use_internal_pcre" != "xyes"; then
  AC_MSG_CHECKING([for system PCRE])
  saved_CPPFLAGS="$CPPFLAGS"
  saved_LIBS="$LIBS"
  pcre_ok=no
  AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <pcre.h>]], [[
      const char *err;
      int off;
      void *re = (void *) pcre_compile("a", 0, &err, &off, NULL);
      (void) re;
  ]])], [pcre_ok=yes], [])
  if test "$pcre_ok" != "yes"; then
    LIBS="$saved_LIBS -lpcre"
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <pcre.h>]], [[
        const char *err;
        int off;
        void *re = (void *) pcre_compile("a", 0, &err, &off, NULL);
        (void) re;
    ]])], [pcre_ok=yes], [])
    if test "$pcre_ok" = "yes"; then
      PCRE_LIBS="-lpcre"
    fi
  fi
  CPPFLAGS="$saved_CPPFLAGS"
  LIBS="$saved_LIBS"
  if test "$pcre_ok" = "yes"; then
    have_pcre="yes"
    AC_MSG_RESULT([yes])
  else
    AC_MSG_RESULT([no])
    AC_MSG_WARN([System PCRE not found; falling back to bundled PCRE])
  fi
else
  AC_MSG_NOTICE([Using bundled PCRE (--enable-internal-pcre)])
fi

AC_SUBST(PCRE_CFLAGS)
AC_SUBST(PCRE_LIBS)
AM_CONDITIONAL(USE_INTERNAL_PCRE, test "x$have_pcre" = "xbuilt-in")

dnl
dnl PAM
dnl
PAM_CFLAGS=""
PAM_LIBS=""
pam_explicit="no"
AC_ARG_ENABLE(pam, AS_HELP_STRING([--disable-pam],[Disable PAM support]),
              [use_pam="$enableval"; pam_explicit="yes"], [use_pam="auto"])

have_pam="no"
if test "x$use_pam" != "xno"; then
  saved_CPPFLAGS="$CPPFLAGS"
  CPPFLAGS="$CPPFLAGS $PAM_CFLAGS"
  AC_MSG_CHECKING([for PAM support])
  for pam_lib in "" "-lpam"; do
    saved_LIBS="$LIBS"
    LIBS="$LIBS $pam_lib"
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <security/pam_appl.h>]], [[
        pam_handle_t *h = NULL;
        struct pam_conv c;
        (void) pam_start("cherokee", "u", &c, &h);
    ]])], [have_pam="yes"; PAM_LIBS="$pam_lib"; LIBS="$saved_LIBS"; break], [LIBS="$saved_LIBS"])
  done
  AC_MSG_RESULT([$have_pam])
  CPPFLAGS="$saved_CPPFLAGS"
  if test "x$have_pam" != "xyes"; then
    if test "x$pam_explicit" = "xyes" && test "x$use_pam" = "xyes"; then
      AC_MSG_ERROR([PAM was requested but the PAM headers or library were not found])
    fi
  fi
  if test "x$have_pam" = "xyes"; then
    saved_LIBS="$LIBS"
    LIBS="$LIBS $PAM_LIBS"
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <security/pam_appl.h>
        extern int _pam_dispatch (pam_handle_t *, int, int);]], [[
        _pam_dispatch(NULL, 0, 1);
    ]])], [have_pam_dispatch=yes], [have_pam_dispatch=no])
    LIBS="$saved_LIBS"
    if test "x$have_pam_dispatch" = "xyes"; then
      AC_DEFINE(HAVE_PAM_DISPATCH, 1, [Have _pam_dispatch function])
    fi
  fi
fi

AC_SUBST(PAM_CFLAGS)
AC_SUBST(PAM_LIBS)
AM_CONDITIONAL(HAVE_PAM, test "x$have_pam" = "xyes")

dnl
dnl crypt()
dnl
AC_CHECK_HEADERS(crypt.h)

AC_CHECK_FUNC(crypt, system_crypt="yes", system_crypt="no")
AC_CHECK_LIB(crypt, crypt, have_crypt_lib="yes", have_crypt_lib="no")
if test "x$have_crypt_lib" = "xyes"; then
	CRYPT_LIBS="-lcrypt"
	AC_SUBST(CRYPT_LIBS)
fi

use_crypt="no"
if test "$system_crypt $have_crypt_lib" != "no no"; then
   use_crypt="yes"
   AC_DEFINE(HAVE_CRYPT, 1, [Have crypt function])
fi

dnl
dnl crypt_r()
dnl
AC_CHECK_FUNC(crypt_r, system_crypt_r="yes", system_crypt_r="no")
AC_CHECK_LIB(crypt, crypt_r, have_crypt_r_lib="yes", have_crypt_r_lib="no")

use_crypt_r="no"
if test "$system_crypt_r $have_crypt_r_lib" != "no no"; then
   use_crypt_r="yes"
   AC_DEFINE(HAVE_CRYPT_R, 1, [Have crypt_r function])
fi

dnl
dnl crypt_r and pthread
dnl
if test "$use_crypt_r" = "yes"; then
   dnl
   dnl crypt_r style
   dnl
   AC_MSG_CHECKING([crypt_r style])
   crypt_r_style=none

   # pthread.h is needed on AIX
   AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <pthread.h>
                   #include <crypt.h>]], [[CRYPTD buffer;]])],[crypt_r_style=cryptd],[])

   if test "$crypt_r_style" = "none"; then
      AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <crypt.h>]], [[struct crypt_data buffer;]])],[crypt_r_style=struct_crypt_data],[])
   fi

   AC_MSG_RESULT([$crypt_r_style])

   if test "$crypt_r_style" = "cryptd"; then
     AC_DEFINE(CRYPT_R_CRYPTD, 1, [Define if crypt_r has uses CRYPTD])
   fi

   if test "$crypt_r_style" = "struct_crypt_data"; then
     AC_DEFINE(CRYPT_R_STRUCT_CRYPT_DATA, 1, [Define if crypt_r uses struct crypt_data])
   fi

   if test "$crypt_r_style" = "none"; then
     AC_MSG_ERROR([Unable to detect data struct is used by crypt_r])
   fi
fi

AM_CONDITIONAL(USE_CRYPT, test "x$use_crypt x$use_crypt_r" != "xno xno")


dnl
dnl OpenSSL
dnl
AC_ARG_WITH(libssl,
    AS_HELP_STRING([--with-libssl@<:@=DIR@:>@],[Include libssl/OpenSSL support (default auto)]),
    [WITH_OPENSSL=$withval],[WITH_OPENSSL=auto])

LIBSSL_CFLAGS=""
LIBSSL_LIBS=""
have_openssl=no
have_openssl_headers=no
have_openssl_libs=no
TLS_LIBRESSL="False"
TLS_OPENSSL_3="False"
TLS_PROVIDER_API="False"
TLS_HYBRID_GROUP=""
TLS_MLDSA="False"

if test "$WITH_OPENSSL" != "no"; then
    case "$WITH_OPENSSL" in
        auto)
            ;;
        yes)
            ;;
        *)
            if test ! -d "$WITH_OPENSSL"; then
                AC_MSG_ERROR([--with-libssl: '$WITH_OPENSSL' is not a directory])
            fi
            LIBSSL_CFLAGS="-I$WITH_OPENSSL/include"
            LIBSSL_LIBS="-L$WITH_OPENSSL/lib"
            ;;
    esac

    if test "$WITH_OPENSSL" = "auto" && test -n "$PKG_CONFIG" && \
       $PKG_CONFIG --exists openssl 2>/dev/null; then
        LIBSSL_CFLAGS=`$PKG_CONFIG --cflags openssl 2>/dev/null`
        LIBSSL_LIBS=`$PKG_CONFIG --libs openssl 2>/dev/null`
    fi

    openssl_probe_libs="$LIBSSL_LIBS"
    case " $openssl_probe_libs " in
        *" -lssl "*) ;;
        *) openssl_probe_libs="$openssl_probe_libs -lssl" ;;
    esac
    case " $openssl_probe_libs " in
        *" -lcrypto "*) ;;
        *) openssl_probe_libs="$openssl_probe_libs -lcrypto" ;;
    esac

    saved_CPPFLAGS="$CPPFLAGS"
    saved_LDFLAGS="$LDFLAGS"
    saved_LIBS="$LIBS"
    CPPFLAGS="$CPPFLAGS $LIBSSL_CFLAGS"
    LIBS="$LIBS $openssl_probe_libs"

    have_openssl_headers=yes
    for openssl_header in openssl/ssl.h openssl/opensslv.h openssl/err.h; do
        AC_CHECK_HEADER([$openssl_header], [], [have_openssl_headers=no])
    done

    if test "$have_openssl_headers" = "yes"; then
        AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <openssl/ssl.h>
#include <openssl/err.h>]], [[
            void *volatile p1 = (void *) &SSL_accept;
            void *volatile p2 = (void *) &CRYPTO_malloc;
            (void) p1;
            (void) p2;
        ]])], [have_openssl_libs=yes], [have_openssl_libs=no])
    fi

    if test "$have_openssl_headers" = "yes" && test "$have_openssl_libs" = "yes"; then
        AC_MSG_CHECKING([whether OpenSSL is 1.0.1 or newer])
        AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <openssl/opensslv.h>]], [[
#if !defined(LIBRESSL_VERSION_NUMBER) && OPENSSL_VERSION_NUMBER < 0x10001000L
#error OpenSSL 1.0.1 or newer is required
#endif
        ]])], [openssl_version_ok=yes], [openssl_version_ok=no])
        AC_MSG_RESULT([$openssl_version_ok])
        if test "$openssl_version_ok" = "yes"; then
            have_openssl=yes
            AC_MSG_CHECKING([whether libssl is LibreSSL])
            AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <openssl/opensslv.h>]], [[
#ifndef LIBRESSL_VERSION_NUMBER
#error not LibreSSL
#endif
            ]])], [TLS_LIBRESSL="True"])
            AC_MSG_RESULT([$TLS_LIBRESSL])
            AC_MSG_CHECKING([whether libssl is OpenSSL 3.0 or newer])
            AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <openssl/opensslv.h>]], [[
#if defined(LIBRESSL_VERSION_NUMBER) || OPENSSL_VERSION_NUMBER < 0x30000000L
#error not OpenSSL 3.0 or newer
#endif
            ]])], [TLS_OPENSSL_3="True"])
            AC_MSG_RESULT([$TLS_OPENSSL_3])

            dnl QA capability probes.  Additive and optional: a missing
            dnl feature only makes the matching QA tests skip.
            AC_MSG_CHECKING([whether libssl has the provider API])
            AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <openssl/provider.h>]], [[
                void *volatile p = (void *) &OSSL_PROVIDER_load;
                (void) p;
            ]])], [TLS_PROVIDER_API="True"], [TLS_PROVIDER_API="False"])
            AC_MSG_RESULT([$TLS_PROVIDER_API])

            AC_MSG_CHECKING([for a hybrid key-exchange group])
            AC_RUN_IFELSE([AC_LANG_PROGRAM([[#include <openssl/ssl.h>
#include <openssl/opensslv.h>
#include <stdio.h>]], [[
                static const char *names[] = {
                    "X25519MLKEM768", "SecP256r1MLKEM768",
                    "SecP384r1MLKEM1024", NULL };
                SSL_CTX    *ctx;
                const char *found = NULL;
                int         i;

                ctx = SSL_CTX_new (SSLv23_server_method ());
                if (ctx == NULL)
                    return 1;
                for (i = 0; names[i] != NULL; i++) {
#if defined(SSL_CTRL_SET_GROUPS_LIST)
                    int ok = SSL_CTX_set1_groups_list (ctx, names[i]);
#elif defined(SSL_CTRL_SET_CURVES_LIST)
                    int ok = SSL_CTX_set1_curves_list (ctx, names[i]);
#else
                    int ok = 0;
#endif
                    if (ok == 1) {
                        found = names[i];
                        break;
                    }
                }
                SSL_CTX_free (ctx);
                if (found == NULL)
                    return 1;
                printf ("%s", found);
                return 0;
            ]])],
            [TLS_HYBRID_GROUP=`./conftest$ac_exeext`],
            [TLS_HYBRID_GROUP=""],
            [TLS_HYBRID_GROUP=""])
            AC_MSG_RESULT([${TLS_HYBRID_GROUP:-none}])

            AC_MSG_CHECKING([whether libssl can generate an ML-DSA key])
            AC_RUN_IFELSE([AC_LANG_PROGRAM([[#include <openssl/evp.h>]], [[
                EVP_PKEY_CTX *pctx;
                EVP_PKEY *pkey = NULL;

                pctx = EVP_PKEY_CTX_new_from_name (NULL, "ML-DSA-65", NULL);
                if (pctx == NULL)
                    return 1;
                if (EVP_PKEY_keygen_init (pctx) <= 0) {
                    EVP_PKEY_CTX_free (pctx);
                    return 1;
                }
                if (EVP_PKEY_keygen (pctx, &pkey) <= 0) {
                    EVP_PKEY_CTX_free (pctx);
                    return 1;
                }
                EVP_PKEY_free (pkey);
                EVP_PKEY_CTX_free (pctx);
                return 0;
            ]])],
            [TLS_MLDSA="True"],
            [TLS_MLDSA="False"],
            [TLS_MLDSA="False"])
            AC_MSG_RESULT([$TLS_MLDSA])
        fi
    fi

    CPPFLAGS="$saved_CPPFLAGS"
    LDFLAGS="$saved_LDFLAGS"
    LIBS="$saved_LIBS"

    if test "$have_openssl" = "yes"; then
        LIBSSL_LIBS="$openssl_probe_libs"
        AC_DEFINE(HAVE_OPENSSL, 1, [Have OpenSSL library])
    else
        LIBSSL_CFLAGS=""
        LIBSSL_LIBS=""
    fi
fi
AC_SUBST(LIBSSL_LIBS)
AC_SUBST(LIBSSL_CFLAGS)
AC_SUBST(TLS_LIBRESSL)
AC_SUBST(TLS_OPENSSL_3)
AC_SUBST(TLS_PROVIDER_API)
AC_SUBST(TLS_HYBRID_GROUP)
AC_SUBST(TLS_MLDSA)
AC_PATH_PROG([OPENSSL_BIN], [openssl], [])
AC_SUBST(OPENSSL_BIN)
AM_CONDITIONAL(HAVE_OPENSSL_BIN, test -n "$OPENSSL_BIN")

AC_MSG_CHECKING(for libssl)
AC_MSG_RESULT([$have_openssl])

if test "$have_openssl" = "no" && test "$WITH_OPENSSL" != "no"; then
    if test "$WITH_OPENSSL" = "auto"; then
        AC_MSG_WARN([OpenSSL not found; building without TLS support])
    else
        AC_MSG_ERROR([OpenSSL was requested but the required headers or libraries were not found])
    fi
fi

AM_CONDITIONAL(USE_OPENSSL, test "x$have_openssl" = "xyes")


dnl
dnl LDAP
dnl
LDAP_CFLAGS=""
LDAP_LIBS=""
have_ldap="no"
ldap_explicit="no"
ldap_path=""
AC_ARG_WITH([ldap],
        AS_HELP_STRING([--with-ldap@<:@=ARG@:>@],[use OpenLDAP development library @<:@default=auto@:>@, optionally specify path to dev libs]),
        [
        ldap_explicit="yes"
        if test "$withval" = "no"; then
            want_ldap="no"
        elif test "$withval" = "yes"; then
            want_ldap="yes"
        else
            want_ldap="yes"
            ldap_path="$withval"
        fi
        ],
        [want_ldap="auto"]
)

if test "x$want_ldap" != "xno"; then
  if test -n "$ldap_path"; then
    if test ! -d "$ldap_path"; then
      AC_MSG_ERROR([--with-ldap: '$ldap_path' is not a directory])
    fi
    LDAP_CFLAGS="-I$ldap_path/include"
    LDAP_LIBS="-L$ldap_path/lib"
  fi
  saved_CPPFLAGS="$CPPFLAGS"
  saved_LIBS="$LIBS"
  CPPFLAGS="$CPPFLAGS $LDAP_CFLAGS"
  AC_MSG_CHECKING([for LDAP support])
  LIBS="$saved_LIBS $LDAP_LIBS -lldap"
  AC_LINK_IFELSE([AC_LANG_PROGRAM([[#define LDAP_DEPRECATED 1
#include <ldap.h>]], [[
      LDAP *ld = ldap_init("localhost", LDAP_PORT);
      (void) ld;
  ]])], [have_ldap="yes"; ldap_link_libs="-lldap"], [])
  if test "x$have_ldap" != "xyes"; then
    LIBS="$saved_LIBS $LDAP_LIBS -lldap -llber"
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[#define LDAP_DEPRECATED 1
#include <ldap.h>]], [[
        LDAP *ld = ldap_init("localhost", LDAP_PORT);
        (void) ld;
    ]])], [have_ldap="yes"; ldap_link_libs="-lldap -llber"], [])
  fi
  LIBS="$saved_LIBS"
  AC_MSG_RESULT([$have_ldap])
  if test "x$have_ldap" = "xyes"; then
    LDAP_LIBS="$LDAP_LIBS $ldap_link_libs"
    LIBS="$saved_LIBS $LDAP_LIBS"
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[#define LDAP_DEPRECATED 1
#include <ldap.h>]], [[
        (void) ldap_start_tls_s(NULL, NULL, NULL);
    ]])], [AC_DEFINE(LDAP_HAVE_START_TLS_S, 1, [Define if you have ldap_start_tls_s])], [])
    LIBS="$saved_LIBS"
  else
    if test "x$ldap_explicit" = "xyes"; then
      AC_MSG_ERROR([LDAP was requested but the LDAP headers or library were not found])
    else
      AC_MSG_WARN([LDAP library not found; disabling LDAP validator])
    fi
  fi
  CPPFLAGS="$saved_CPPFLAGS"
fi

AC_SUBST(LDAP_CFLAGS)
AC_SUBST(LDAP_LIBS)
AM_CONDITIONAL(HAVE_LDAP, test "x$have_ldap" = "xyes")


dnl
dnl Check for MySQL: Execution of a string containing multiple
dnl statements was introduced in the MySQL release 5.0.0
dnl
AX_LIB_MYSQL(5.0.0)


dnl
dnl GeoIP library
dnl
GEOIP_CFLAGS=""
GEOIP_LIBS=""
have_geoip="no"
geoip_explicit="no"
geoip_path=""
AC_ARG_WITH([geoip],
        AS_HELP_STRING([--with-geoip@<:@=ARG@:>@],[use the GeoIP library @<:@default=auto@:>@, optionally specify path to dev libs]),
        [
        geoip_explicit="yes"
        if test "$withval" = "no"; then
            want_geoip="no"
        elif test "$withval" = "yes"; then
            want_geoip="yes"
        else
            want_geoip="yes"
            geoip_path="$withval"
        fi
        ],
        [want_geoip="auto"]
)

if test "x$want_geoip" != "xno"; then
  if test -n "$geoip_path"; then
    if test ! -d "$geoip_path"; then
      AC_MSG_ERROR([--with-geoip: '$geoip_path' is not a directory])
    fi
    GEOIP_CFLAGS="-I$geoip_path/include"
    GEOIP_LIBS="-L$geoip_path/lib"
  fi
  saved_CPPFLAGS="$CPPFLAGS"
  saved_LIBS="$LIBS"
  CPPFLAGS="$CPPFLAGS $GEOIP_CFLAGS"
  LIBS="$LIBS $GEOIP_LIBS -lGeoIP"
  AC_MSG_CHECKING([for GeoIP library])
  AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <GeoIP.h>]], [[
      GeoIP *gi = GeoIP_new(0);
      if (gi != NULL) {
          GeoIP_delete(gi);
      }
  ]])], [have_geoip="yes"], [have_geoip="no"])
  AC_MSG_RESULT([$have_geoip])
  CPPFLAGS="$saved_CPPFLAGS"
  LIBS="$saved_LIBS"
  if test "x$have_geoip" = "xyes"; then
    GEOIP_LIBS="$GEOIP_LIBS -lGeoIP"
    AC_DEFINE(HAVE_GEOIP, 1, [Have GeoIP library])
  else
    if test "x$geoip_explicit" = "xyes"; then
      AC_MSG_ERROR([GeoIP was requested but the GeoIP headers or library were not found])
    else
      AC_MSG_WARN([GeoIP library not found; disabling GeoIP rule])
    fi
  fi
fi

AC_SUBST(GEOIP_CFLAGS)
AC_SUBST(GEOIP_LIBS)
AM_CONDITIONAL(HAVE_GEOIP, test "x$have_geoip" = "xyes")


dnl
dnl FFMpeg library (streaming handler needs FFmpeg 5.1 or newer:
dnl libavformat >= 59.27, libavcodec >= 59.37, libavutil >= 57.28)
dnl
FFMPEG_CFLAGS=""
FFMPEG_LIBS=""
FFMPEG_VERSION=""
have_ffmpeg="no"
ffmpeg_explicit="no"
ffmpeg_path=""
ffmpeg_pkgs="no"
ffmpeg_too_old="no"
AC_ARG_WITH([ffmpeg],
        AS_HELP_STRING([--with-ffmpeg@<:@=ARG@:>@],[use FFmpeg 5.1 or newer for the streaming handler @<:@default=auto@:>@, optionally specify path to dev libs]),
        [
        ffmpeg_explicit="yes"
        if test "$withval" = "no"; then
            want_ffmpeg="no"
        elif test "$withval" = "yes"; then
            want_ffmpeg="yes"
        else
            want_ffmpeg="yes"
            ffmpeg_path="$withval"
        fi
        ],
        [want_ffmpeg="auto"]
)

if test "x$want_ffmpeg" != "xno"; then
  if test -n "$ffmpeg_path"; then
    if test ! -d "$ffmpeg_path"; then
      AC_MSG_ERROR([--with-ffmpeg: '$ffmpeg_path' is not a directory])
    fi
    FFMPEG_CFLAGS="-I$ffmpeg_path/include"
    FFMPEG_LIBS="-L$ffmpeg_path/lib"
  elif test -n "$PKG_CONFIG" && \
       $PKG_CONFIG --exists libavformat libavcodec libavutil 2>/dev/null; then
    if $PKG_CONFIG --exists 'libavformat >= 59.27' 'libavcodec >= 59.37' 'libavutil >= 57.28' 2>/dev/null; then
      FFMPEG_CFLAGS=`$PKG_CONFIG --cflags libavformat libavcodec libavutil 2>/dev/null`
      FFMPEG_LIBS=`$PKG_CONFIG --libs libavformat libavcodec libavutil 2>/dev/null`
      FFMPEG_VERSION=`$PKG_CONFIG --modversion libavformat libavcodec libavutil 2>/dev/null | tr '\n' ' ' | sed 's/ *$//'`
      ffmpeg_pkgs="yes"
    else
      ffmpeg_too_old="yes"
    fi
  fi
  if test "x$ffmpeg_too_old" != "xyes" && test "x$ffmpeg_pkgs" != "xyes"; then
    FFMPEG_LIBS="$FFMPEG_LIBS -lavformat -lavcodec -lavutil"
  fi

  if test "x$ffmpeg_too_old" != "xyes"; then
    saved_CPPFLAGS="$CPPFLAGS"
    saved_LIBS="$LIBS"
    CPPFLAGS="$CPPFLAGS $FFMPEG_CFLAGS"
    LIBS="$LIBS $FFMPEG_LIBS"
    AC_MSG_CHECKING([for FFmpeg 5.1 API (libavformat >= 59.27, libavcodec >= 59.37, libavutil >= 57.28)])
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[
        #include <libavformat/avformat.h>
        #include <libavcodec/avcodec.h>
        #include <libavutil/avutil.h>
        #if LIBAVFORMAT_VERSION_MAJOR < 59 || (LIBAVFORMAT_VERSION_MAJOR == 59 && LIBAVFORMAT_VERSION_MINOR < 27)
        #error libavformat is older than 59.27
        #endif
        #if LIBAVCODEC_VERSION_MAJOR < 59 || (LIBAVCODEC_VERSION_MAJOR == 59 && LIBAVCODEC_VERSION_MINOR < 37)
        #error libavcodec is older than 59.37
        #endif
        #if LIBAVUTIL_VERSION_MAJOR < 57 || (LIBAVUTIL_VERSION_MAJOR == 57 && LIBAVUTIL_VERSION_MINOR < 28)
        #error libavutil is older than 57.28
        #endif
    ]], [[
        AVFormatContext *ctx = NULL;
        AVPacket *pkt = av_packet_alloc();
        avformat_open_input(&ctx, "", NULL, NULL);
        avformat_find_stream_info(ctx, NULL);
        avformat_seek_file(ctx, -1, INT64_MIN, 0, 0, AVSEEK_FLAG_BACKWARD);
        av_seek_frame(ctx, -1, 0, AVSEEK_FLAG_BACKWARD);
        avformat_flush(ctx);
        if (pkt) av_packet_unref(pkt);
        av_packet_free(&pkt);
        avformat_close_input(&ctx);
    ]])], [have_ffmpeg="yes"], [have_ffmpeg="no"])
    AC_MSG_RESULT([$have_ffmpeg])
    CPPFLAGS="$saved_CPPFLAGS"
    LIBS="$saved_LIBS"
  fi
  if test "x$have_ffmpeg" = "xyes"; then
    :
  else
    FFMPEG_CFLAGS=""
    FFMPEG_LIBS=""
    FFMPEG_VERSION=""
    if test "x$ffmpeg_explicit" = "xyes"; then
      AC_MSG_ERROR([FFmpeg 5.1 or newer was requested but the required libraries were not found or are too old (need libavformat >= 59.27, libavcodec >= 59.37, libavutil >= 57.28)])
    else
      AC_MSG_WARN([FFmpeg 5.1 or newer (libavformat >= 59.27, libavcodec >= 59.37, libavutil >= 57.28) not found; disabling streaming handler])
    fi
  fi
fi

if test "x$have_ffmpeg" = "xyes"; then
  if test -n "$FFMPEG_VERSION"; then
    ffmpeg_summary="yes ($FFMPEG_VERSION)"
  else
    ffmpeg_summary="yes"
  fi
else
  ffmpeg_summary="no"
fi

AC_SUBST(FFMPEG_CFLAGS)
AC_SUBST(FFMPEG_LIBS)
AM_CONDITIONAL(HAVE_FFMPEG, test "x$have_ffmpeg" = "xyes")


dnl
dnl zlib compression
dnl
ZLIB_CFLAGS=""
ZLIB_LIBS=""
have_zlib="no"
zlib_explicit="no"
zlib_path=""
AC_ARG_WITH([zlib],
        AS_HELP_STRING([--with-zlib@<:@=auto|yes|no|DIR@:>@],[use system zlib 1.2.12 or newer @<:@default=auto@:>@]),
        [
        zlib_explicit="yes"
        if test "$withval" = "no"; then
            want_zlib="no"
        elif test "$withval" = "yes" || test "$withval" = "auto"; then
            want_zlib="$withval"
        else
            want_zlib="yes"
            zlib_path="$withval"
        fi
        ],
        [want_zlib="auto"]
)

if test "x$want_zlib" != "xno"; then
  if test -n "$zlib_path"; then
    if test ! -d "$zlib_path"; then
      AC_MSG_ERROR([--with-zlib: '$zlib_path' is not a directory])
    fi
    zlib_dir_lib="no"
    for zlib_candidate in "$zlib_path"/lib/libz.*; do
      if test -e "$zlib_candidate"; then
        zlib_dir_lib="yes"
      fi
    done
    if test ! -f "$zlib_path/include/zlib.h" || test "x$zlib_dir_lib" != "xyes"; then
      AC_MSG_ERROR([zlib 1.2.12 or newer was requested but its headers or library were not found])
    fi
    ZLIB_CFLAGS="-I$zlib_path/include"
    ZLIB_LIBS="-L$zlib_path/lib"
  fi
  zlib_pkgs="no"
  if test -z "$zlib_path" && test -n "$PKG_CONFIG" && \
     $PKG_CONFIG --exists zlib 2>/dev/null && \
     $PKG_CONFIG --atleast-version=1.2.12 zlib 2>/dev/null; then
    ZLIB_CFLAGS=`$PKG_CONFIG --cflags zlib 2>/dev/null`
    ZLIB_LIBS=`$PKG_CONFIG --libs zlib 2>/dev/null`
    zlib_pkgs="yes"
  fi
  if test "x$zlib_pkgs" != "xyes"; then
    ZLIB_LIBS="$ZLIB_LIBS -lz"
  fi

  saved_CPPFLAGS="$CPPFLAGS"
  saved_LIBS="$LIBS"
  CPPFLAGS="$CPPFLAGS $ZLIB_CFLAGS"
  LIBS="$LIBS $ZLIB_LIBS"

  zlib_header="no"
  zlib_version_ok="no"
  zlib_libs_ok="no"
  AC_CHECK_HEADER([zlib.h], [zlib_header="yes"], [zlib_header="no"])
  if test "x$zlib_header" = "xyes"; then
    AC_MSG_CHECKING([whether zlib is 1.2.12 or newer])
    AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <zlib.h>]], [[
#if !defined(ZLIB_VERNUM) || ZLIB_VERNUM < 0x12c0
#error zlib 1.2.12 or newer is required
#endif
    ]])], [zlib_version_ok="yes"], [zlib_version_ok="no"])
    AC_MSG_RESULT([$zlib_version_ok])
    AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <zlib.h>]], [[
        void *volatile p1 = (void *) &deflateInit2_;
        void *volatile p2 = (void *) &deflate;
        void *volatile p3 = (void *) &deflateEnd;
        void *volatile p4 = (void *) &zlibVersion;
        (void) p1; (void) p2; (void) p3; (void) p4;
    ]])], [zlib_libs_ok="yes"], [zlib_libs_ok="no"])
  fi

  CPPFLAGS="$saved_CPPFLAGS"
  LIBS="$saved_LIBS"

  if test "x$zlib_header" = "xyes" && \
     test "x$zlib_version_ok" = "xyes" && \
     test "x$zlib_libs_ok" = "xyes"; then
    have_zlib="yes"
    AC_DEFINE(HAVE_ZLIB, 1, [Have zlib compression library])
  else
    ZLIB_CFLAGS=""
    ZLIB_LIBS=""
    if test "x$zlib_explicit" = "xyes"; then
      AC_MSG_ERROR([zlib 1.2.12 or newer was requested but its headers or library were not found])
    else
      AC_MSG_ERROR([zlib 1.2.12 or newer is required for the gzip and deflate encoders; install zlib or configure with --without-zlib])
    fi
  fi
else
  AC_MSG_WARN([zlib support disabled; the gzip and deflate encoders will not be built])
fi

if test "x$have_zlib" = "xyes"; then
  ZLIB_ENCODER_SAMPLE_RULE="vserver!1!rule!5!encoder!gzip = 1"
else
  ZLIB_ENCODER_SAMPLE_RULE="# zlib support disabled in this build: gzip encoder rule omitted"
fi

if test "x$have_zlib" = "xyes"; then
  HAVE_ZLIB="True"
else
  HAVE_ZLIB="False"
fi
AC_MSG_CHECKING(for zlib)
AC_MSG_RESULT([$have_zlib])
AC_SUBST(ZLIB_CFLAGS)
AC_SUBST(ZLIB_LIBS)
AC_SUBST([ZLIB_ENCODER_SAMPLE_RULE])
AC_SUBST([HAVE_ZLIB])
AM_CONDITIONAL(HAVE_ZLIB, test "x$have_zlib" = "xyes")

dnl
dnl Brotli encoder library
dnl
BROTLI_CFLAGS=""
BROTLI_LIBS=""
have_brotli="no"
brotli_explicit="no"
brotli_path=""
AC_ARG_WITH([brotli],
        AS_HELP_STRING([--with-brotli@<:@=auto|yes|no|DIR@:>@],[use the Brotli encoder library 1.0.9 or newer @<:@default=auto@:>@]),
        [
        if test "$withval" = "no"; then
            want_brotli="no"
        elif test "$withval" = "yes"; then
            want_brotli="yes"
            brotli_explicit="yes"
        elif test "$withval" = "auto"; then
            want_brotli="auto"
        else
            want_brotli="yes"
            brotli_explicit="yes"
            brotli_path="$withval"
        fi
        ],
        [want_brotli="auto"]
)

if test "x$want_brotli" != "xno"; then
  if test -n "$brotli_path"; then
    if test ! -d "$brotli_path"; then
      AC_MSG_ERROR([--with-brotli: '$brotli_path' is not a directory])
    fi
    brotli_dir_lib="no"
    for brotli_candidate in "$brotli_path"/lib/libbrotli*; do
      if test -e "$brotli_candidate"; then
        brotli_dir_lib="yes"
      fi
    done
    if test ! -f "$brotli_path/include/brotli/encode.h" || test "x$brotli_dir_lib" != "xyes"; then
      AC_MSG_ERROR([Brotli 1.0.9 or newer was requested but its headers or library were not found])
    fi
    BROTLI_CFLAGS="-I$brotli_path/include"
    BROTLI_LIBS="-L$brotli_path/lib"
  fi

  brotli_pkgs="no"
  brotli_version_ok="no"
  if test -n "$PKG_CONFIG"; then
    if test -n "$brotli_path"; then
      brotli_pc_path="$brotli_path/lib/pkgconfig:$brotli_path/lib64/pkgconfig:$brotli_path/share/pkgconfig"
      if PKG_CONFIG_PATH="$brotli_pc_path${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}" \
         $PKG_CONFIG --exists libbrotlienc 2>/dev/null && \
         PKG_CONFIG_PATH="$brotli_pc_path${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}" \
         $PKG_CONFIG --atleast-version=1.0.9 libbrotlienc 2>/dev/null; then
        brotli_version_ok="yes"
      fi
    elif $PKG_CONFIG --exists libbrotlienc 2>/dev/null; then
      if $PKG_CONFIG --atleast-version=1.0.9 libbrotlienc 2>/dev/null; then
        BROTLI_CFLAGS=`$PKG_CONFIG --cflags libbrotlienc libbrotlicommon 2>/dev/null`
        BROTLI_LIBS=`$PKG_CONFIG --libs libbrotlienc libbrotlicommon 2>/dev/null`
        brotli_pkgs="yes"
        brotli_version_ok="yes"
      fi
    fi
  fi
  if test "x$brotli_pkgs" != "xyes" && test "x$brotli_version_ok" = "xyes"; then
    BROTLI_LIBS="$BROTLI_LIBS -lbrotlienc -lbrotlicommon"
  fi

  if test "x$brotli_version_ok" = "xyes"; then
    saved_CPPFLAGS="$CPPFLAGS"
    saved_LIBS="$LIBS"
    CPPFLAGS="$CPPFLAGS $BROTLI_CFLAGS"
    LIBS="$LIBS $BROTLI_LIBS"

    brotli_header="no"
    brotli_libs="no"
    AC_CHECK_HEADER([brotli/encode.h], [brotli_header="yes"], [brotli_header="no"])
    if test "x$brotli_header" = "xyes"; then
      AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <brotli/encode.h>]], [[
          void *volatile p1 = (void *) &BrotliEncoderCreateInstance;
          void *volatile p2 = (void *) &BrotliEncoderDestroyInstance;
          void *volatile p3 = (void *) &BrotliEncoderSetParameter;
          void *volatile p4 = (void *) &BrotliEncoderCompressStream;
          void *volatile p5 = (void *) &BrotliEncoderIsFinished;
          void *volatile p6 = (void *) &BrotliEncoderHasMoreOutput;
          void *volatile p7 = (void *) &BrotliEncoderVersion;
          (void) p1; (void) p2; (void) p3; (void) p4;
          (void) p5; (void) p6; (void) p7;
      ]])], [brotli_libs="yes"], [brotli_libs="no"])
    fi

    CPPFLAGS="$saved_CPPFLAGS"
    LIBS="$saved_LIBS"

    if test "x$brotli_header" = "xyes" && test "x$brotli_libs" = "xyes"; then
      have_brotli="yes"
      AC_DEFINE(HAVE_BROTLI, 1, [Have Brotli encoder library])
    fi
  fi

  if test "x$have_brotli" != "xyes"; then
    BROTLI_CFLAGS=""
    BROTLI_LIBS=""
    if test "x$brotli_explicit" = "xyes"; then
      AC_MSG_ERROR([Brotli 1.0.9 or newer was requested but its headers, library or pkg-config metadata were not found])
    else
      AC_MSG_WARN([Brotli library or pkg-config metadata not found; disabling brotli encoder])
    fi
  fi
fi

if test "x$have_brotli" = "xyes"; then
  HAVE_BROTLI="True"
else
  HAVE_BROTLI="False"
fi
AC_MSG_CHECKING(for brotli)
AC_MSG_RESULT([$have_brotli])
AC_SUBST(BROTLI_CFLAGS)
AC_SUBST(BROTLI_LIBS)
AC_SUBST([HAVE_BROTLI])
AM_CONDITIONAL(HAVE_BROTLI, test "x$have_brotli" = "xyes")

dnl
dnl Zstandard encoder library
dnl
ZSTD_CFLAGS=""
ZSTD_LIBS=""
have_zstd="no"
zstd_explicit="no"
zstd_path=""
AC_ARG_WITH([zstd],
        AS_HELP_STRING([--with-zstd@<:@=auto|yes|no|DIR@:>@],[use the Zstandard library 1.4.0 or newer @<:@default=auto@:>@]),
        [
        if test "$withval" = "no"; then
            want_zstd="no"
        elif test "$withval" = "yes"; then
            want_zstd="yes"
            zstd_explicit="yes"
        elif test "$withval" = "auto"; then
            want_zstd="auto"
        else
            want_zstd="yes"
            zstd_explicit="yes"
            zstd_path="$withval"
        fi
        ],
        [want_zstd="auto"]
)

if test "x$want_zstd" != "xno"; then
  if test -n "$zstd_path"; then
    if test ! -d "$zstd_path"; then
      AC_MSG_ERROR([--with-zstd: '$zstd_path' is not a directory])
    fi
    zstd_dir_lib="no"
    for zstd_candidate in "$zstd_path"/lib/libzstd.*; do
      if test -e "$zstd_candidate"; then
        zstd_dir_lib="yes"
      fi
    done
    if test ! -f "$zstd_path/include/zstd.h" || test "x$zstd_dir_lib" != "xyes"; then
      AC_MSG_ERROR([Zstandard 1.4.0 or newer was requested but its headers or library were not found])
    fi
    ZSTD_CFLAGS="-I$zstd_path/include"
    ZSTD_LIBS="-L$zstd_path/lib"
  fi

  zstd_pkgs="no"
  zstd_version_ok="yes"
  if test -z "$zstd_path" && test -n "$PKG_CONFIG" && \
     $PKG_CONFIG --exists libzstd 2>/dev/null; then
    if $PKG_CONFIG --atleast-version=1.4.0 libzstd 2>/dev/null; then
      ZSTD_CFLAGS=`$PKG_CONFIG --cflags libzstd 2>/dev/null`
      ZSTD_LIBS=`$PKG_CONFIG --libs libzstd 2>/dev/null`
      zstd_pkgs="yes"
    else
      zstd_version_ok="no"
    fi
  fi
  if test "x$zstd_pkgs" != "xyes" && test "x$zstd_version_ok" = "xyes"; then
    ZSTD_LIBS="$ZSTD_LIBS -lzstd"
  fi

  if test "x$zstd_version_ok" = "xyes"; then
    saved_CPPFLAGS="$CPPFLAGS"
    saved_LIBS="$LIBS"
    CPPFLAGS="$CPPFLAGS $ZSTD_CFLAGS"
    LIBS="$LIBS $ZSTD_LIBS"

    zstd_header="no"
    zstd_version="no"
    zstd_libs="no"
    AC_CHECK_HEADER([zstd.h], [zstd_header="yes"], [zstd_header="no"])
    if test "x$zstd_header" = "xyes"; then
      AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <zstd.h>]], [[
#if !defined(ZSTD_VERSION_NUMBER) || ZSTD_VERSION_NUMBER < 10400
#error zstd 1.4.0 or newer is required
#endif
      ]])], [zstd_version="yes"], [zstd_version="no"])
      if test "x$zstd_version" = "xyes"; then
        AC_LINK_IFELSE([AC_LANG_PROGRAM([[#include <zstd.h>]], [[
            void *volatile p1 = (void *) &ZSTD_createCCtx;
            void *volatile p2 = (void *) &ZSTD_freeCCtx;
            void *volatile p3 = (void *) &ZSTD_compressStream2;
            void *volatile p4 = (void *) &ZSTD_CCtx_setParameter;
            void *volatile p5 = (void *) &ZSTD_minCLevel;
            void *volatile p6 = (void *) &ZSTD_maxCLevel;
            void *volatile p7 = (void *) &ZSTD_isError;
            void *volatile p8 = (void *) &ZSTD_getErrorName;
            (void) p1; (void) p2; (void) p3; (void) p4;
            (void) p5; (void) p6; (void) p7; (void) p8;
        ]])], [zstd_libs="yes"], [zstd_libs="no"])
      fi
    fi

    CPPFLAGS="$saved_CPPFLAGS"
    LIBS="$saved_LIBS"

    if test "x$zstd_header" = "xyes" && test "x$zstd_version" = "xyes" && test "x$zstd_libs" = "xyes"; then
      have_zstd="yes"
      AC_DEFINE(HAVE_ZSTD, 1, [Have Zstandard library])
    fi
  fi

  if test "x$have_zstd" != "xyes"; then
    ZSTD_CFLAGS=""
    ZSTD_LIBS=""
    if test "x$zstd_explicit" = "xyes"; then
      AC_MSG_ERROR([Zstandard 1.4.0 or newer was requested but its headers or library were not found])
    else
      AC_MSG_WARN([Zstandard library or API not found; disabling zstd encoder])
    fi
  fi
fi

if test "x$have_zstd" = "xyes"; then
  HAVE_ZSTD="True"
else
  HAVE_ZSTD="False"
fi
AC_MSG_CHECKING(for zstd)
AC_MSG_RESULT([$have_zstd])
AC_SUBST(ZSTD_CFLAGS)
AC_SUBST(ZSTD_LIBS)
AC_SUBST([HAVE_ZSTD])
AM_CONDITIONAL(HAVE_ZSTD, test "x$have_zstd" = "xyes")


dnl
dnl WWW root directory, and user/group
dnl
AC_ARG_WITH(wwwroot, AS_HELP_STRING([--with-wwwroot=DIR],[Set the WWW root directory]),
		  WWW_ROOT="$withval", WWW_ROOT="$localstatedir/www")
AC_SUBST(WWW_ROOT)

AC_ARG_WITH(cgiroot, AS_HELP_STRING([--with-cgiroot=DIR],[Set the CGI directory]),
		  CGI_ROOT="$withval", CGI_ROOT="$libdir/cgi-bin")
AC_SUBST(CGI_ROOT)

AC_ARG_WITH(wwwuser, AS_HELP_STRING([--with-wwwuser=USER],[Set default execution user]),
		  WWW_USER="$withval", WWW_USER="")
if test -n "$WWW_USER"; then
  case "$WWW_USER" in
    *@<:@!A-Za-z0-9_.+-@:>@*)
      AC_MSG_ERROR([--with-wwwuser: "$WWW_USER" contains invalid characters (allowed: letters, digits, '.', '_', '+', '-')]) ;;
  esac
fi
AC_SUBST(WWW_USER)

AC_ARG_WITH(wwwgroup, AS_HELP_STRING([--with-wwwgroup=GROUP],[Set default execution group]),
		  WWW_GROUP="$withval", WWW_GROUP="")
if test -n "$WWW_GROUP"; then
  case "$WWW_GROUP" in
    *@<:@!A-Za-z0-9_.+-@:>@*)
      AC_MSG_ERROR([--with-wwwgroup: "$WWW_GROUP" contains invalid characters (allowed: letters, digits, '.', '_', '+', '-')]) ;;
  esac
fi
AC_SUBST(WWW_GROUP)


dnl
dnl PHP fcgi
dnl
AC_ARG_WITH(php, AS_HELP_STRING([--with-php=/path/to/php],[Path to php-fpm or php-cgi]),
	       PHPCGI="$withval", PHPCGI="")

dnl If no php, try to find it
if test "x$PHPCGI" = "x"; then
  for bin in php-fpm php-cgi php; do
    for p in /usr/lib/cgi-bin /usr/sbin /usr/bin /usr/local/sbin /usr/local/bin /opt/local/sbin /opt/local/bin /usr/gnu/sbin /usr/gnu/bin; do
	 if test -x "$p/$bin"; then
        PHPCGI="$p/$bin"
        break
	 fi
    done
    if test "x$PHPCGI" != x; then
	 break
    fi
  done
fi

dnl Try in the $PATH
if test "x$PHPCGI" = "x"; then
   AC_PATH_PROGS(PHPCGI, [php-fpm php-cgi])
fi

dnl Last, desperate option
if test "x$PHPCGI" = "x"; then
   php-cgi -v 1>/dev/null 2>&1
   if test "$?" != "0"; then
      PHPCGI="php-cgi"
   fi
fi

AC_SUBST(PHPCGI)

dnl Ensures it support FastCGI
AC_MSG_CHECKING([$PHPCGI supports FastCGI])
if test "x$PHPCGI" = "x"; then
   AC_MSG_RESULT([no])
else
   $PHPCGI -v -d session.save_path=/tmp | grep 'fcgi' >/dev/null 2>/dev/null
   if test $? != 0; then
      PHPCGI=""
      AC_MSG_RESULT([no, use --with-php])
   else
      AC_MSG_RESULT([yes])
   fi
fi

dnl
dnl Python (build, documentation and QA)
dnl
have_python="no"

AC_ARG_WITH([python], AS_HELP_STRING([--with-python=/path/to/python3],[Path to Python 3 interpreter for build, docs and QA]),
          PYTHON="$withval",
[
   AC_CACHE_VAL([ac_cv_path_PYTHON],
     [AC_PATH_PROGS_FEATURE_CHECK([PYTHON], [python3 python3.13 python3.12 python3.11 python3.10 python3.9 python3.8],
        [$ac_path_PYTHON -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1 &&
        ac_cv_path_PYTHON=$ac_path_PYTHON ac_path_PYTHON_found=:])])
   if test "x$ac_cv_path_PYTHON" != "x"; then
     PYTHON="$ac_cv_path_PYTHON"
   fi
])

if test "x$PYTHON" != "x"; then
   AC_MSG_CHECKING([for Python 3.8 or newer])
   if $PYTHON -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
     have_python="yes"
     AC_MSG_RESULT([$PYTHON])
     AC_SUBST(PYTHON)
   else
     AC_MSG_RESULT([no])
     AC_MSG_ERROR([
*** Cherokee requires Python 3.8 or newer for the build, documentation
*** and QA tools. Please use --with-python to specify a suitable interpreter.])
   fi
else
    AC_MSG_ERROR([
*** Python 3.8 or newer is required for the build, documentation and QA
*** tools. Please install python3 or use --with-python.])
fi

dnl
dnl Cherokee admin (optional legacy Python 2 component)
dnl
wants_admin="auto"
admin_explicit="no"
AC_ARG_ENABLE([admin],
          AS_HELP_STRING([--enable-admin],[Build Cherokee-admin (requires Python 2)]),
          [wants_admin="$enableval"; admin_explicit="yes"], [])

AC_ARG_WITH([admin-python], AS_HELP_STRING([--with-admin-python=/path/to/python2],[Path to Python 2 interpreter for admin]),
          ADMIN_PYTHON="$withval",
[
   AC_PATH_PROGS(ADMIN_PYTHON, [python2 python2.7 python2.6 python2.5 python2.4])
])

admin_python_ok="no"
if test "x$ADMIN_PYTHON" != "x"; then
   if $ADMIN_PYTHON -c 'import sys; sys.exit(0 if sys.version_info[[0]] == 2 else 1)' >/dev/null 2>&1; then
      admin_python_ok="yes"
      AC_DEFINE_UNQUOTED(PATH_PYTHON2, ["$ADMIN_PYTHON"], [Define path to Python 2.x interpreter for admin])
   fi
fi

if test "x$wants_admin" != "xno"; then
   if test "x$admin_python_ok" != "xyes"; then
      if test "x$admin_explicit" = "xyes"; then
         AC_MSG_ERROR([
*** Cherokee-admin requires Python 2, but no Python 2 interpreter was found.
*** Install Python 2 or use --disable-admin to build without the legacy admin UI.])
      else
         AC_MSG_WARN([Python 2 was not found; disabling Cherokee-admin. Use --with-admin-python to enable it.])
         wants_admin="no"
      fi
   fi
else
   wants_admin="no"
fi
AC_SUBST(ADMIN_PYTHON)
AM_CONDITIONAL(INSTALL_ADMIN, test "x$wants_admin" != "xno")

dnl
dnl Native Language Support
dnl
if test "x$wants_admin" = "xyes"; then
  nls_default="yes"
else
  nls_default="no"
fi
AM_PO_SUBDIRS

if test "x$USE_NLS" = "xyes"; then
   AC_CHECK_PROG([HAVE_MSGFMT], [msgfmt], [yes], [no])

   if test "x$HAVE_MSGFMT" = "xno"; then
      if test "x$nls_explicit" = "xyes" || test "x$wants_admin" = "xyes"; then
         AC_MSG_ERROR([msgfmt not found. Install the 'gettext' package or pass --disable-nls to configure.])
      else
         AC_MSG_WARN([msgfmt not found; disabling NLS])
         USE_NLS="no"
      fi
   fi
fi

AM_CONDITIONAL(NLS_ENABLED, test "x$USE_NLS" = "xyes")

dnl
dnl Static and dynamic modules
dnl
all_modules="error_redir error_nn server_info file dirlist cgi fcgi scgi uwsgi proxy redir common ssi secdownload empty_gif drop admin custom_error dbslayer streaming gzip deflate brotli zstd ncsa combined custom pam ldap mysql htpasswd plain htdigest authlist round_robin ip_hash failover directory extensions request header exists fullpath method from bind tls geoip url_arg v_or wildcard rehost target_ip evhost post_track post_report libssl render_rrd rrd not and or"

available_modules=""
for mod in $all_modules; do
  mod_available="yes"
  case "$mod" in
    pam) test "x$have_pam" = "xyes" || mod_available="no" ;;
    ldap) test "x$have_ldap" = "xyes" || mod_available="no" ;;
    mysql|dbslayer) test "x$have_mysql" = "xyes" || mod_available="no" ;;
    geoip) test "x$have_geoip" = "xyes" || mod_available="no" ;;
    htpasswd) test "x$use_crypt" = "xyes" || mod_available="no" ;;
    libssl) test "x$have_openssl" = "xyes" || mod_available="no" ;;
    streaming) test "x$have_ffmpeg" = "xyes" || mod_available="no" ;;
    gzip|deflate) test "x$have_zlib" = "xyes" || mod_available="no" ;;
    brotli) test "x$have_brotli" = "xyes" || mod_available="no" ;;
    zstd) test "x$have_zstd" = "xyes" || mod_available="no" ;;
  esac
  if test "x$mod_available" = "xyes"; then
    available_modules="$available_modules $mod"
  fi
done

AC_ARG_ENABLE(static-module,
  AS_HELP_STRING([--enable-static-module=MODULE],[Link MODULE statically; repeatable, or use all]), [], [])

selected_static_modules=""
select_all_static="no"
if test "x$cherokee_static_module_bare" = "xyes"; then
  AC_MSG_ERROR([--enable-static-module requires a module name or 'all'])
fi
for mod_value in $cherokee_static_module_values; do
  if test -z "$mod_value" || test "x$mod_value" = "xyes"; then
    AC_MSG_ERROR([--enable-static-module requires a module name or 'all'])
  fi
  if test "x$mod_value" = "xno"; then
    continue
  fi
  if test "x$mod_value" = "xall"; then
    select_all_static="yes"
    continue
  fi
  case " $all_modules " in
    *" $mod_value "*) ;;
    *) AC_MSG_ERROR([unknown static module '$mod_value']) ;;
  esac
  case " $available_modules " in
    *" $mod_value "*) ;;
    *) AC_MSG_ERROR([static module '$mod_value' is not available with the current dependency configuration]) ;;
  esac
  case " $selected_static_modules " in
    *" $mod_value "*) ;;
    *) selected_static_modules="$selected_static_modules $mod_value" ;;
  esac
done

if test "x$select_all_static" = "xyes"; then
  selected_static_modules="$available_modules"
fi

is_static_selected() {
  case " $selected_static_modules " in
    *" $1 "*) return 0 ;;
    *) return 1 ;;
  esac
}

add_calls=""
init_calls=""
headers=""
ext_defs=""

for mod in $available_modules; do
  AC_MSG_CHECKING([module "$mod"])

  if is_static_selected "$mod"; then
    ext_defs="$ext_defs \n extern cherokee_plugin_info_t cherokee_${mod}_info;"
    headers="$headers \n void PLUGIN_INIT_NAME($mod) (cherokee_plugin_loader_t *loader);"
    add_calls="$add_calls \n add_static_entry (loader, \"$mod\", PLUGIN_INFO_PTR($mod));"
    init_calls="$init_calls \n PLUGIN_INIT_NAME($mod)(loader);"
    AC_MSG_RESULT([static])
  else
    AC_MSG_RESULT([dynamic])
  fi
done

AC_MSG_CHECKING([loader.autoconf files])
mkdir cherokee 2>/dev/null
printf "$ext_defs\n"                                 > cherokee/loader.autoconf.h
printf "$headers \n\n $add_calls \n\n $init_calls\n" > cherokee/loader.autoconf.inc
AC_MSG_RESULT([done])

dnl
dnl Static/Dynamic modules
dnl
AM_CONDITIONAL(STATIC_HANDLER_SERVER_INFO,    is_static_selected server_info)
AM_CONDITIONAL(STATIC_HANDLER_FILE,           is_static_selected file)
AM_CONDITIONAL(STATIC_HANDLER_ADMIN,          is_static_selected admin)
AM_CONDITIONAL(STATIC_HANDLER_DIRLIST,        is_static_selected dirlist)
AM_CONDITIONAL(STATIC_HANDLER_CGI,            is_static_selected cgi)
AM_CONDITIONAL(STATIC_HANDLER_FCGI,           is_static_selected fcgi)
AM_CONDITIONAL(STATIC_HANDLER_SCGI,           is_static_selected scgi)
AM_CONDITIONAL(STATIC_HANDLER_UWSGI,          is_static_selected uwsgi)
AM_CONDITIONAL(STATIC_HANDLER_REDIR,          is_static_selected redir)
AM_CONDITIONAL(STATIC_HANDLER_ERROR_REDIR,    is_static_selected error_redir)
AM_CONDITIONAL(STATIC_HANDLER_ERROR_NN,       is_static_selected error_nn)
AM_CONDITIONAL(STATIC_HANDLER_COMMON,         is_static_selected common)
AM_CONDITIONAL(STATIC_HANDLER_PROXY,          is_static_selected proxy)
AM_CONDITIONAL(STATIC_HANDLER_SSI,            is_static_selected ssi)
AM_CONDITIONAL(STATIC_HANDLER_SECDOWNLOAD,    is_static_selected secdownload)
AM_CONDITIONAL(STATIC_HANDLER_EMPTY_GIF,      is_static_selected empty_gif)
AM_CONDITIONAL(STATIC_HANDLER_DROP,           is_static_selected drop)
AM_CONDITIONAL(STATIC_HANDLER_CUSTOM_ERROR,   is_static_selected custom_error)
AM_CONDITIONAL(STATIC_HANDLER_DBSLAYER,       is_static_selected dbslayer)
AM_CONDITIONAL(STATIC_HANDLER_STREAMING,      is_static_selected streaming)
AM_CONDITIONAL(STATIC_HANDLER_RENDER_RRD,     is_static_selected render_rrd)
AM_CONDITIONAL(STATIC_ENCODER_GZIP,           is_static_selected gzip)
AM_CONDITIONAL(STATIC_ENCODER_DEFLATE,        is_static_selected deflate)
AM_CONDITIONAL(STATIC_ENCODER_BROTLI,         is_static_selected brotli)
AM_CONDITIONAL(STATIC_ENCODER_ZSTD,           is_static_selected zstd)
AM_CONDITIONAL(STATIC_LOGGER_NCSA,            is_static_selected ncsa)
AM_CONDITIONAL(STATIC_LOGGER_COMBINED,        is_static_selected combined)
AM_CONDITIONAL(STATIC_LOGGER_CUSTOM,          is_static_selected custom)
AM_CONDITIONAL(STATIC_VALIDATOR_PAM,          is_static_selected pam)
AM_CONDITIONAL(STATIC_VALIDATOR_LDAP,         is_static_selected ldap)
AM_CONDITIONAL(STATIC_VALIDATOR_MYSQL,        is_static_selected mysql)
AM_CONDITIONAL(STATIC_VALIDATOR_HTPASSWD,     is_static_selected htpasswd)
AM_CONDITIONAL(STATIC_VALIDATOR_PLAIN,        is_static_selected plain)
AM_CONDITIONAL(STATIC_VALIDATOR_HTDIGEST,     is_static_selected htdigest)
AM_CONDITIONAL(STATIC_VALIDATOR_FILE,         is_static_selected plain || is_static_selected htpasswd || is_static_selected htdigest)
AM_CONDITIONAL(STATIC_VALIDATOR_AUTHLIST,     is_static_selected authlist)
AM_CONDITIONAL(STATIC_BALANCER_ROUND_ROBIN,   is_static_selected round_robin)
AM_CONDITIONAL(STATIC_BALANCER_IP_HASH,       is_static_selected ip_hash)
AM_CONDITIONAL(STATIC_BALANCER_FAILOVER,      is_static_selected failover)
AM_CONDITIONAL(STATIC_CRYPTOR_LIBSSL,         is_static_selected libssl)
AM_CONDITIONAL(STATIC_RULE_DIRECTORY,         is_static_selected directory)
AM_CONDITIONAL(STATIC_RULE_EXTENSIONS,        is_static_selected extensions)
AM_CONDITIONAL(STATIC_RULE_REQUEST,           is_static_selected request)
AM_CONDITIONAL(STATIC_RULE_HEADER,            is_static_selected header)
AM_CONDITIONAL(STATIC_RULE_EXISTS,            is_static_selected exists)
AM_CONDITIONAL(STATIC_RULE_FULL_PATH,         is_static_selected fullpath)
AM_CONDITIONAL(STATIC_RULE_BIND,              is_static_selected bind)
AM_CONDITIONAL(STATIC_RULE_TLS,               is_static_selected tls)
AM_CONDITIONAL(STATIC_RULE_METHOD,            is_static_selected method)
AM_CONDITIONAL(STATIC_RULE_FROM,              is_static_selected from)
AM_CONDITIONAL(STATIC_RULE_GEOIP,             is_static_selected geoip)
AM_CONDITIONAL(STATIC_RULE_URL_ARG,           is_static_selected url_arg)
AM_CONDITIONAL(STATIC_VRULE_OR,               is_static_selected v_or)
AM_CONDITIONAL(STATIC_VRULE_WILDCARD,         is_static_selected wildcard)
AM_CONDITIONAL(STATIC_VRULE_REHOST,           is_static_selected rehost)
AM_CONDITIONAL(STATIC_VRULE_TARGET_IP,        is_static_selected target_ip)
AM_CONDITIONAL(STATIC_GEN_EVHOST,             is_static_selected evhost)
AM_CONDITIONAL(STATIC_POST_TRACK,             is_static_selected post_track)
AM_CONDITIONAL(STATIC_POST_REPORT,            is_static_selected post_report)
AM_CONDITIONAL(STATIC_COLLECTOR_RRD,          is_static_selected rrd)
AM_CONDITIONAL(STATIC_RULE_NOT,               is_static_selected not)
AM_CONDITIONAL(STATIC_RULE_AND,               is_static_selected and)
AM_CONDITIONAL(STATIC_RULE_OR,                is_static_selected or)

dnl Expand configure directory variables to concrete paths for the
dnl configured templates while leaving standard Makefile variable
dnl references intact.
cherokee_expand_path() {
  cherokee_val="$1"
  cherokee_iter=0
  while test "$cherokee_iter" -lt 20; do
    case "$cherokee_val" in
      *'${'*)
        cherokee_rest=${cherokee_val#*\$\{}
        cherokee_name=${cherokee_rest%%\}*}
        case "$cherokee_name" in
          prefix|exec_prefix|bindir|sbindir|libdir|includedir|datadir|sysconfdir|localstatedir|docdir|localedir|datarootdir|runstatedir|PACKAGE_TARNAME|PACKAGE_NAME)
            eval "cherokee_repl=\${$cherokee_name}"
            cherokee_token='${'"$cherokee_name"'}'
            cherokee_pre=${cherokee_val%%"$cherokee_token"*}
            cherokee_post=${cherokee_val#*"$cherokee_token"}
            cherokee_val="${cherokee_pre}${cherokee_repl}${cherokee_post}"
            ;;
          *) break ;;
        esac
        ;;
      *) break ;;
    esac
    cherokee_iter=`expr $cherokee_iter + 1`
  done
  printf '%s' "$cherokee_val"
}
test "x$prefix" = xNONE && prefix=$ac_default_prefix
test "x$exec_prefix" = xNONE && exec_prefix='${prefix}'
AC_SUBST([CHEROKEE_PATH_PREFIX])
AC_SUBST([CHEROKEE_PATH_EXEC_PREFIX])
AC_SUBST([CHEROKEE_PATH_BINDIR])
AC_SUBST([CHEROKEE_PATH_SBINDIR])
AC_SUBST([CHEROKEE_PATH_LIBDIR])
AC_SUBST([CHEROKEE_PATH_INCLUDEDIR])
AC_SUBST([CHEROKEE_PATH_DATADIR])
AC_SUBST([CHEROKEE_PATH_SYSCONFDIR])
AC_SUBST([CHEROKEE_PATH_LOCALSTATEDIR])
AC_SUBST([CHEROKEE_PATH_DOCDIR])
AC_SUBST([CHEROKEE_PATH_LOCALEDIR])
AC_SUBST([CHEROKEE_PATH_WWW_ROOT])
AC_SUBST([CHEROKEE_PATH_CGI_ROOT])
CHEROKEE_PATH_PREFIX=`cherokee_expand_path "$prefix"`
CHEROKEE_PATH_EXEC_PREFIX=`cherokee_expand_path "$exec_prefix"`
CHEROKEE_PATH_BINDIR=`cherokee_expand_path "$bindir"`
CHEROKEE_PATH_SBINDIR=`cherokee_expand_path "$sbindir"`
CHEROKEE_PATH_LIBDIR=`cherokee_expand_path "$libdir"`
CHEROKEE_PATH_INCLUDEDIR=`cherokee_expand_path "$includedir"`
CHEROKEE_PATH_DATADIR=`cherokee_expand_path "$datadir"`
CHEROKEE_PATH_SYSCONFDIR=`cherokee_expand_path "$sysconfdir"`
CHEROKEE_PATH_LOCALSTATEDIR=`cherokee_expand_path "$localstatedir"`
CHEROKEE_PATH_DOCDIR=`cherokee_expand_path "$docdir"`
CHEROKEE_PATH_LOCALEDIR=`cherokee_expand_path "$localedir"`
CHEROKEE_PATH_WWW_ROOT=`cherokee_expand_path "$WWW_ROOT"`
CHEROKEE_PATH_CGI_ROOT=`cherokee_expand_path "$CGI_ROOT"`

dnl
dnl Public configuration header (installed cherokee-config.h)
dnl
CHEROKEE_PUBLIC_CONFIG_DEFINES=""
public_config_macros="_ALL_SOURCE _COSMO_SOURCE _DARWIN_C_SOURCE _GNU_SOURCE _HPUX_ALT_XOPEN_SOCKET_API _MINIX _NETBSD_SOURCE _OPENBSD_SOURCE _POSIX_1_SOURCE _POSIX_PTHREAD_SEMANTICS _TANDEM_SOURCE __EXTENSIONS__ HAVE_ARPA_INET_H HAVE_DLFCN_H HAVE_ENDIAN_H HAVE_FCNTL_H HAVE_GRP_H HAVE_INLINE HAVE_INTTYPES_H HAVE_MACHINE_ENDIAN_H HAVE_MALLOC HAVE_NETINET_IN_H HAVE_PTHREAD HAVE_PTHREAD_H HAVE_PTHREAD_MUTEXATTR_SETKIND_NP HAVE_PTHREAD_MUTEXATTR_SETTYPE HAVE_PWD_H HAVE_SCHED_H HAVE_SCHED_YIELD HAVE_SOCKADDR_IN6 HAVE_SOCKADDR_UN HAVE_STDINT_H HAVE_STRCASESTR HAVE_STRLCAT HAVE_STRNSTR HAVE_STRSEP HAVE_SYS_ENDIAN_H HAVE_SYS_FCNTL_H HAVE_SYS_ISA_DEFS_H HAVE_SYS_MACHINE_H HAVE_SYS_SOCKET_H HAVE_SYS_TIME_H HAVE_SYS_UIO_H HAVE_SYS_VARARGS HAVE_VA_LIST_AS_ARRAY"
for public_macro in $public_config_macros; do
  public_line=$(awk -v m="$public_macro" '$1 == "#define" && $2 == m { line = $0 } END { if (line != "") print line }' confdefs.h)
  if test -n "$public_line"; then
    CHEROKEE_PUBLIC_CONFIG_DEFINES="${CHEROKEE_PUBLIC_CONFIG_DEFINES}
$public_line"
  fi
done
AC_SUBST([CHEROKEE_PUBLIC_CONFIG_DEFINES])

if test "$ac_cv_sizeof_off_t" = "$ac_cv_sizeof_unsigned_long_long"; then
  CHEROKEE_PUBLIC_FMT_OFFSET="%llu"
  CHEROKEE_PUBLIC_FMT_OFFSET_HEX="%llx"
  CHEROKEE_PUBLIC_CST_OFFSET="unsigned long long"
elif test "$ac_cv_sizeof_off_t" = "$ac_cv_sizeof_unsigned_long"; then
  CHEROKEE_PUBLIC_FMT_OFFSET="%lu"
  CHEROKEE_PUBLIC_FMT_OFFSET_HEX="%lx"
  CHEROKEE_PUBLIC_CST_OFFSET="unsigned long"
else
  AC_MSG_ERROR([unable to determine an output format for off_t])
fi

if test "$ac_cv_sizeof_size_t" = "$ac_cv_sizeof_unsigned_int"; then
  CHEROKEE_PUBLIC_FMT_SIZE="%d"
  CHEROKEE_PUBLIC_FMT_SIZE_HEX="%x"
  CHEROKEE_PUBLIC_CST_SIZE="unsigned int"
elif test "$ac_cv_sizeof_size_t" = "$ac_cv_sizeof_unsigned_long_long"; then
  CHEROKEE_PUBLIC_FMT_SIZE="%llu"
  CHEROKEE_PUBLIC_FMT_SIZE_HEX="%llx"
  CHEROKEE_PUBLIC_CST_SIZE="unsigned long long"
elif test "$ac_cv_sizeof_size_t" = "$ac_cv_sizeof_unsigned_long"; then
  CHEROKEE_PUBLIC_FMT_SIZE="%lu"
  CHEROKEE_PUBLIC_FMT_SIZE_HEX="%lx"
  CHEROKEE_PUBLIC_CST_SIZE="unsigned long"
else
  AC_MSG_ERROR([unable to determine an output format for size_t])
fi
AC_SUBST([CHEROKEE_PUBLIC_FMT_OFFSET])
AC_SUBST([CHEROKEE_PUBLIC_FMT_OFFSET_HEX])
AC_SUBST([CHEROKEE_PUBLIC_CST_OFFSET])
AC_SUBST([CHEROKEE_PUBLIC_FMT_SIZE])
AC_SUBST([CHEROKEE_PUBLIC_FMT_SIZE_HEX])
AC_SUBST([CHEROKEE_PUBLIC_CST_SIZE])

AC_CONFIG_FILES([Makefile
                 admin/CTK/CTK/Makefile
                 admin/CTK/CTK-run
                 admin/CTK/Makefile
                 admin/CTK/static/Makefile
                 admin/CTK/static/css/Makefile
                 admin/CTK/static/images/Makefile
                 admin/CTK/static/js/Makefile
                 admin/Makefile
                 admin/icons/Makefile
                 admin/plugins/Makefile
                 admin/static/Makefile
                 admin/static/css/Makefile
                 admin/static/images/Makefile
                 admin/static/images/flags/Makefile
                 admin/static/images/other/Makefile
                 admin/static/images/wizards/Makefile
                 admin/static/js/Makefile
                 admin/wizards/Makefile
                 admin/configured.py
                 cget/Makefile
                 cherokee-config
                 cherokee.pc
                 cherokee.spec
                 cherokee/cherokee-config.h
                 cherokee/Makefile
                 constants.h
                 cherokee.conf.sample
                 performance.conf.sample
                 http-cherokee.xml
                 contrib/Makefile
                 contrib/cherokee_init-script
                 contrib/cherokee_upstart-script
                 dbslayer/Makefile
                 doc/Makefile
                 icons/Makefile
                 m4/Makefile
                 org.cherokee.webserver.plist
                 packages/Makefile
                 packages/osx/Description.plist
                 packages/osx/Info.plist
                 packages/osx/Makefile
                 po/Makefile
                 po/admin/Makefile.in
                 qa/Makefile
                 qa/conf.py
                 themes/Makefile
                 themes/default/Makefile
                 themes/firefox3/Makefile
                 themes/plain/Makefile
                 themes/white/Makefile
                 www/Makefile])
AC_OUTPUT


methods=""
if test "$have_epoll"        = yes; then methods="${methods}epoll ";  fi
if test "$have_kqueue"       = yes; then methods="${methods}kqueue "; fi
if test "$have_poll"         = yes; then methods="${methods}poll ";   fi
if test "$have_port"         = yes; then methods="${methods}port ";   fi
if test "$have_select"       = yes; then methods="${methods}select";  fi

if test "$use_crypt_r" = "yes"; then
	crypt_type="multithread"
elif test "$use_crypt" = "yes"; then
	crypt_type="single thread"
else
	crypt_type="no"
fi

static_summary=`printf '%s' "$selected_static_modules" | sed -e 's/^ *//' -e 's/ *$//'`
if test "x$select_all_static" = "xyes"; then
  static_summary="all"
elif test -z "$static_summary"; then
  static_summary="none"
fi

printf '\n============================\n'
printf 'Install prefix        %s\n' "$prefix"
printf 'CFLAGS                %s\n' "$CFLAGS"
printf 'trace                 %s\n' "$enable_trace"
printf 'backtracing           %s\n' "$enable_backtraces"
printf 'sendfile()            %s\n' "$with_sendfile_support"
printf 'IPv6 support          %s\n' "$have_ipv6"
i=1
for m in $methods; do
	printf 'Polling method %s      %s\n' "$i" "$m"
	i=`expr $i + 1`
done
printf 'Threading support     %s\n' "$have_pthread"
printf 'OpenSSL support       %s\n' "$have_openssl"
printf 'PCRE library          %s\n' "$have_pcre"
printf 'Compatible PAM        %s\n' "$have_pam"
printf 'Python                %s (%s)\n' "$have_python" "$PYTHON"
printf 'LDAP                  %s\n' "$have_ldap"
printf 'MySQL                 %s\n' "$have_mysql"
printf 'GeoIP                 %s\n' "$have_geoip"
printf 'FFMpeg                %s\n' "$ffmpeg_summary"
printf 'zlib compression      %s\n' "$have_zlib"
printf 'Brotli compression    %s\n' "$have_brotli"
printf 'Zstandard compression %s\n' "$have_zstd"
printf 'NLS support           %s\n' "$USE_NLS"
printf 'Admin support         %s\n' "$wants_admin"
printf 'Static modules        %s\n' "$static_summary"
printf 'crypt support         %s\n' "$crypt_type"
if test "x$is_beta" = "xyes"; then
printf 'Beta release          %s\n' "$PACKAGE_PATCH_VERSION"
fi
printf '\n'
printf 'Installation dir      %s\n' "$CHEROKEE_PATH_BINDIR"
printf '============================\n\n'
if test "x$cherokeepath" != "x" ; then
	printf 'Warning: You have an old copy of Cherokee at %s.\n\n' "$cherokeepath"
fi

cat <<THEEND
+------------------------------------------------------------------+
| License:                                                         |
| This software is subject to the GPL License, available in this   |
| distribution in the file COPYING. Please, remember that any copy |
| distribution or modification of the software is subject to it.   |
+------------------------------------------------------------------+

Thank you for using Cherokee.
THEEND
