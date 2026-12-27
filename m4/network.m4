dnl
dnl check for working getaddrinfo()
dnl
dnl Note that if the system doesn't have gai_strerror(), we
dnl can't use getaddrinfo() because we can't get strings
dnl describing the error codes.
dnl
AC_DEFUN([APR_CHECK_WORKING_GETADDRINFO],[
  AC_CACHE_CHECK(for working getaddrinfo, ac_cv_working_getaddrinfo,[
  AC_RUN_IFELSE([AC_LANG_SOURCE([[
#include <stdlib.h>
#include <netdb.h>
#include <string.h>
#include <sys/types.h>
#include <sys/socket.h>

int main(void) {
    struct addrinfo hints, *ai;
    int error;

    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    error = getaddrinfo("127.0.0.1", NULL, &hints, &ai);
    if (error) {
        exit(1);
    }
    if (ai->ai_addr->sa_family != AF_INET) {
        exit(1);
    }
    freeaddrinfo(ai);
    exit(0);
}
]])],[
  ac_cv_working_getaddrinfo="yes"
],[
  ac_cv_working_getaddrinfo="no"
],[
  ac_cv_working_getaddrinfo="yes"
])])
if test "$ac_cv_working_getaddrinfo" = "yes"; then
  if test "$ac_cv_func_gai_strerror" != "yes"; then
    ac_cv_working_getaddrinfo="no"
  else
    AC_DEFINE(HAVE_GETADDRINFO, 1, [Define if getaddrinfo exists and works well
enough for APR])
  fi
fi
])

dnl
dnl check for working getnameinfo()
dnl
AC_DEFUN([APR_CHECK_WORKING_GETNAMEINFO],[
  AC_CACHE_CHECK(for working getnameinfo, ac_cv_working_getnameinfo,[
  AC_RUN_IFELSE([AC_LANG_SOURCE([[
#include <stdlib.h>
#include <netdb.h>
#include <string.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>

int main(void) {
    struct sockaddr_in sa;
    char hbuf[256];
    int error;

    sa.sin_family = AF_INET;
    sa.sin_port = 0;
    sa.sin_addr.s_addr = inet_addr("127.0.0.1");
#ifdef SIN6_LEN
    sa.sin_len = sizeof(sa);
#endif

    error = getnameinfo((const struct sockaddr *)&sa, sizeof(sa),
                        hbuf, 256, NULL, 0,
                        NI_NUMERICHOST);
    if (error) {
        exit(1);
    } else {
        exit(0);
    }
}
]])],[
  ac_cv_working_getnameinfo="yes"
],[
  ac_cv_working_getnameinfo="no"
],[
  ac_cv_working_getnameinfo="yes"
])])
if test "$ac_cv_working_getnameinfo" = "yes"; then
  AC_DEFINE(HAVE_GETNAMEINFO, 1, [Define if getnameinfo exists])
fi
])


AC_DEFUN([AC_ACME_SOCKADDR_IN6],
    [AC_MSG_CHECKING(if struct sockaddr_in6 exists)
    AC_CACHE_VAL(ac_cv_acme_sockaddr_in6,
        AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[
#include <sys/types.h>
#include <sys/socket.h>
#include <netinet/in.h>]], [[struct sockaddr_in6 sa6]])],[ac_cv_acme_sockaddr_in6=yes],[ac_cv_acme_sockaddr_in6=no]))
    AC_MSG_RESULT($ac_cv_acme_sockaddr_in6)
    if test $ac_cv_acme_sockaddr_in6 = yes ; then
            AC_DEFINE(HAVE_SOCKADDR_IN6, 1, [HAVE_SOCKADDR_IN6])
    fi])


dnl
dnl Checks to see if struct sockaddr_un exists
dnl
dnl usage:
dnl
dnl     AC_ACME_SOCKADDR_UN
dnl
dnl results:
dnl
dnl     HAVE_SOCKADDR_UN (defined)
dnl
AC_DEFUN([AC_ACME_SOCKADDR_UN],
    [AC_MSG_CHECKING(if struct sockaddr_un exists)
    AC_CACHE_VAL(ac_cv_acme_sockaddr_un,
        AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/un.h>]], [[struct sockaddr_un sa6]])],[ac_cv_acme_sockaddr_un=yes],[ac_cv_acme_sockaddr_un=no]))
    AC_MSG_RESULT($ac_cv_acme_sockaddr_un)
    if test $ac_cv_acme_sockaddr_un = yes ; then
            AC_DEFINE(HAVE_SOCKADDR_UN, 1, [HAVE_SOCKADDR_UN])
    fi])




AC_DEFUN([HYDRA_TCP_CORK], [

AC_MSG_CHECKING([whether TCP_CORK is a valid TCP socket option])
AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <sys/socket.h>
#include <netinet/tcp.h>
#include <netinet/in.h>
]], [[
  int one = 1, fd;
  if (setsockopt(fd, IPPROTO_TCP, TCP_CORK,
                    (void *) &one, sizeof (one)) == -1)
      return -1;
  return 0;

]])],[dnl *** FOUND
AC_DEFINE( HAVE_TCP_CORK, 1, TCP_CORK was found and will be used)
AC_MSG_RESULT(yes)],[dnl *** NOT FOUND
AC_MSG_RESULT(no)
])

])

AC_DEFUN([HYDRA_TCP_NOPUSH], [

AC_MSG_CHECKING([whether TCP_NOPUSH is a valid TCP socket option])
AC_COMPILE_IFELSE([AC_LANG_PROGRAM([[#include <sys/socket.h>
#include <netinet/tcp.h>
#include <netinet/in.h>
]], [[
  int one = 1, fd;
  if (setsockopt(fd, IPPROTO_TCP, TCP_NOPUSH,
                    (void *) &one, sizeof (one)) == -1)
      return -1;
  return 0;

]])],[dnl *** FOUND
AC_DEFINE( HAVE_TCP_NOPUSH, 1, TCP_NOPUSH was found and will be used)
AC_MSG_RESULT(yes)],[dnl *** NOT FOUND
AC_MSG_RESULT(no)
])

])
