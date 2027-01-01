# Macros
#
CODING_BUG = """It looks like you've hit a bug in the server. Please, \
do not hesitate to report it at http://bugs.cherokee-project.com/ so  \
the developer team can fix it."""

UNKNOWN_CAUSE = """An unexpected error has just occurred in the \
server. The cause of the issue is unknown. Please, do not hesitate to \
report it at http://bugs.cherokee-project.com/ so the developer team \
can fix it."""

SYSTEM_ISSUE = """The issue seems to be related to your system."""

BROKEN_CONFIG = """The configuration file seems to be broken."""

INTERNAL_ISSUE = """The server found an internal problem. """


# cherokee/proxy_host.c
#
e('PROXY_HEADER_PARSE',
  title = "Could not parse header from the back-end",
  desc  = "It looks like the back-end server sent a malformed HTTP response.",
  debug = "Dump of the header buffer (len=%d): %s")


# cherokee/source.c
#
e('SOURCE_NONBLOCK',
  title = "Failed to set nonblocking (fd=%d): ${errno}",
  desc  = SYSTEM_ISSUE)


# cherokee/rrd_tools.c
#
e('RRD_NO_BINARY',
  title   = "Could not find the rrdtool binary.",
  desc    = "A custom rrdtool binary has not been defined, and the server could not find one in the $PATH.",
  debug   = "PATH=%s",
  admin   = '/general#tabs_general-0',
  show_bt = False)

e('RRD_EXECV',
  title = "execv failed cmd='%s': ${errno}",
  desc  = SYSTEM_ISSUE)

e('RRD_FORK',
  title = "Fork failed pid=%d: ${errno}",
  desc  = SYSTEM_ISSUE)

e('RRD_WRITE',
  title = "Cannot write in %s: ${errno}",
  desc  = SYSTEM_ISSUE)

e('RRD_DIR_PERMS',
  title = "Insufficient permissions to work with the RRD directory: %s",
  desc  = SYSTEM_ISSUE,
  admin = '/general#tabs_general-0')

e('RRD_MKDIR_WRITE',
  title = "Cannot create the '%s' directory; or the directory doesn't have write permissions",
  desc  = SYSTEM_ISSUE,
  admin = '/general#tabs_general-0')


# cherokee/balancer_ip_hash.c
#
e('BALANCER_IP_REACTIVE',
  title = "Taking source='%s' back on-line: %d active.",
  desc  = "The server is re-enabling one of the Information Sources.")

e('BALANCER_IP_DISABLE',
  title = "Taking source='%s' off-line. Active %d.",
  desc  = "The server is disabling one of the Information Sources.")

e('BALANCER_IP_EXHAUSTED',
  title = "Sources exhausted: re-enabling one.",
  desc  = "All the information sources are disabled at this moment. Cherokee needs to re-enable at least one.")


# cherokee/balancer_failover.c
#
e('BALANCER_FAILOVER_REACTIVE',
  title = "Taking source='%s' back on-line.",
  desc  = "The server is re-enabling one of the Information Sources.")

e('BALANCER_FAILOVER_DISABLE',
  title = "Taking source='%s' off-line.",
  desc  = "The server is disabling one of the Information Sources.")

e('BALANCER_FAILOVER_ENABLE_ALL',
  title = "Taking all sources back on-line.",
  desc  = "All the Information Sources have been off-lined. The server is re-enabling all of them in order to start over again.")


# cherokee/resolv_cache.c
#
e('RESOLVE_TIMEOUT',
  title = "Timed out while resolving '%s'",
  desc  = "For some reason, Cherokee could not resolve the hostname.")


# cherokee/validator_authlist.c
#
e('VALIDATOR_AUTHLIST_USER',
  title = "Could not read 'user' value for '%s'",
  desc  = BROKEN_CONFIG)

e('VALIDATOR_AUTHLIST_PASSWORD',
  title = "Could not read 'password' value for '%s'",
  desc  = BROKEN_CONFIG)

e('VALIDATOR_AUTHLIST_EMPTY',
  title = "Empty authlist: Access will be denied.",
  desc  = "The access to this resource will be denied as long as the list of allowed users is empty.")


# cherokee/validator_pam.c
#
e('VALIDATOR_PAM_DELAY',
  title = "Setting pam fail delay failed",
  desc  = "Cherokee could not configure PAM propertly. Most likely you have found an incompatibility issue between Cherokee and your system PAM library.")

e('VALIDATOR_PAM_AUTH',
  title = "User '%s' - not authenticated: %s",
  desc  = "Most likely the password did not match")

e('VALIDATOR_PAM_ACCOUNT',
  title = "User '%s' - invalid account: %s",
  desc  = "The specified user does not exist on the system.")


# cherokee/validator_ldap.c
#
e('VALIDATOR_LDAP_KEY',
  title = "Validator LDAP: Unknown key: '%s'",
  desc  = BROKEN_CONFIG)

e('VALIDATOR_LDAP_PROPERTY',
  title = "The LDAP validation module requires a '%s' property",
  desc  = "It looks like you did not fill a required property. Check the LDAP details and try again.")

e('VALIDATOR_LDAP_SECURITY',
  title = "Security problem found in LDAP validation config",
  desc  = "LDAP validator: Potential security problem found: anonymous bind validation. Check (RFC 2251, section 4.2.2)")

e('VALIDATOR_LDAP_CONNECT',
  title = "Could not connect to LDAP: %s:%d: '${errno}'",
  desc = SYSTEM_ISSUE)

e('VALIDATOR_LDAP_V3',
  title = "Could not set the LDAP version 3: %s",
  desc = SYSTEM_ISSUE)

e('VALIDATOR_LDAP_CA',
  title = "Could not set CA file %s: %s",
  desc = SYSTEM_ISSUE)

e('VALIDATOR_LDAP_STARTTLS',
  title = "cannot StartTLS, it is not supported by LDAP client libraries",
  desc = SYSTEM_ISSUE)

e('VALIDATOR_LDAP_BIND',
  title = "Could not bind (%s:%d): %s:%s : %s",
  desc = SYSTEM_ISSUE)

e('VALIDATOR_LDAP_SEARCH',
  title = "Could not search in LDAP server: %s",
  desc = SYSTEM_ISSUE)


# cherokee/validator_file.c
#
e('VALIDATOR_FILE',
  title = "Unknown path type '%s'",
  desc  = BROKEN_CONFIG)

e('VALIDATOR_FILE_NO_FILE',
  title = "File based validators need a password file",
  desc  = "This validation modules reads a local file in order to get the authorizated user list. The configuration specifies. Please try to reconfigure the details and ensure a filename is provided.")


# cherokee/validator.c
#
e('VALIDATOR_METHOD_UNKNOWN',
  title = "Unknown authentication method '%s'",
  desc  = BROKEN_CONFIG)


# cherokee/handler_*.c
#
e('HANDLER_REGEX_GROUPS',
  title = "Too many groups in the regex",
  desc  = "The specified regular expression is wrong. Please double check it.")

e('HANDLER_NO_BALANCER',
  title = "The handler needs a balancer",
  desc  = BROKEN_CONFIG)


# cherokee/handler_secdownload.c
#
e('HANDLER_SECDOWN_SECRET',
  title = "Handler secdownload needs a secret",
  desc  = "You must define a passphrase to be used as shared secret between the Hidden Downloads handler and the script you use to generate the URLs.")


# cherokee/handler_server_info.c
#
e('HANDLER_SRV_INFO_MOD',
  title = "Unknown module type (%d)",
  desc  = CODING_BUG)

e('HANDLER_SRV_INFO_TYPE',
  title = "Unknown ServerInfo type: '%s'",
  desc  = "Your configuration file is either broken, obsolete or has been tampered with. You need to reconfigure the verbosity of your ServerInfo handler.")


# cherokee/handler_file.c
#
e('HANDLER_FILE_TIME_PARSE',
  title = "Unparseable time '%s'")


# cherokee/handler_ssi.c
#
e('HANDLER_SSI_PROPERTY',
  title = "Unknown SSI property: '%s'",
  desc  = BROKEN_CONFIG)


# cherokee/handler_fcgi.c
#
e('HANDLER_FCGI_VERSION',
  title = "Parsing error: unknown version")

e('HANDLER_FCGI_PARSING',
  title = "Parsing error: unknown type")

e('HANDLER_FCGI_STDERR',
  title = "%s")

e('HANDLER_FCGI_BALANCER',
  title = "Found a FastCGI handler without a Load Balancer",
  desc  = BROKEN_CONFIG)


# cherokee/handler_error_redir.c
#
e('HANDLER_ERROR_REDIR_CODE',
  title = "Wrong error code: '%s'",
  desc  = BROKEN_CONFIG)

e('HANDLER_ERROR_REDIR_URL',
  title = "HTTP Error %d redirection: An 'url' property is required",
  desc  = BROKEN_CONFIG)


# cherokee/handler_dirlist.c
#
e('HANDLER_DIRLIST_THEME',
  title = "Could not load theme '%s': %s",
  desc  = "Either the directory where your theme resides has been deleted, or the permissions are wrong.")

e('HANDLER_DIRLIST_BAD_THEME',
  title = "The theme is incomplete",
  desc  = "Most likely someone has inadvertedly deleted some of the files of your theme. Please try to restore the files or change your theme selection.")


# cherokee/handler_post_report.c
#
e('HANDLER_POST_REPORT_LANG',
  title = "Unrecognized language '%s'",
  desc  = "Cherokee's POST status reporter supports a number of output languages and formats, including: JSON, Python, PHP and Ruby.")


# cherokee/handler_dbslayer.c
#
e('HANDLER_DBSLAYER_LANG',
  title = "Unrecognized language '%s'",
  desc  = "Cherokee's DBSlayer supports a number of output languages and formats, including: JSON, Python, PHP and Ruby. Please reconfigure the DBSlayer rule to match one of those.")

e('HANDLER_DBSLAYER_BALANCER',
  title = "DBSlayer handler needs a balancer",
  desc  = "The DBSlayer handler needs must specify a load balancing strategy and a list of target hosts to attend the load. At least one host is required. Please ensure it is correctly configured.")


# cherokee/handler_custom_error.c
#
e('HANDLER_CUSTOM_ERROR_HTTP',
  title = "Handler custom error needs an HTTP error value.",
  desc  = BROKEN_CONFIG)


# cherokee/handler_cgi.c
#
e('HANDLER_CGI_SET_PROP',
  title = "Setting pipe properties fd=%d: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('HANDLER_CGI_SETID',
  title = "%s: could not set UID %d",
  desc  = "Most probably the server is not running as root, and therefore it cannot switch to a new user. If you want Cherokee to be able to change use UID to execute CGIs, you'll have to run it as root.")

e('HANDLER_CGI_EXECUTE',
  title = "Could not execute '%s': %s",
  desc  = SYSTEM_ISSUE)

e('HANDLER_CGI_GET_HOSTNAME',
  title = "Error getting host name.",
  desc  = SYSTEM_ISSUE)



# cherokee/config_entry.c
#
e('CONFIG_ENTRY_BAD_TYPE',
  title = "Wrong plug-in: The module must implement a handler.",
  desc  = "The server tried to set a handler, but the loaded plug-in contained another sort of module.")


# cherokee/balancer_*.c
#
e('BALANCER_EMPTY',
  title = "The Load Balancer cannot be empty",
  desc  = BROKEN_CONFIG)

e('BALANCER_UNDEFINED',
  title = "Balancer defined without a value",
  desc  = BROKEN_CONFIG)

e('BALANCER_NO_KEY',
  title = "Balancer: No '%s' log has been defined.",
  desc  = BROKEN_CONFIG)

e('BALANCER_BAD_SOURCE',
  title = "Could not find source '%s'",
  desc  = "For some reason the load balancer module is using a missing Information Source. Please recheck that it uses a correct one.",
  admin = "/source")

e('BALANCER_ONLINE_SOURCE',
  title = "Taking source='%s' back on-line",
  desc  = "The information source is being re-enabled.")

e('BALANCER_OFFLINE_SOURCE',
  title = "Taking source='%s' back on-line",
  desc  = "The information source is being disabled.")

e('BALANCER_EXHAUSTED',
  title = "Sources exhausted: re-enabling one.",
  desc  = "All the Information Sources have been off-lined. The server needs to re-enable at least one of them.")


# cherokee/encoder_*.c
#
e('ENCODER_NOT_SET_VALUE',
  title = "Encoder init error",
  desc  = "The server did not found a valid initialization value for the encoder",
  debug = "%s")

e('ENCODER_DEFLATEINIT2',
  title = "deflateInit2(): %s",
  desc  = SYSTEM_ISSUE)

e('ENCODER_DEFLATEEND',
  title = "deflateEnd(): %s",
  desc  = SYSTEM_ISSUE)

e('ENCODER_DEFLATE',
  title = "deflate(): err=%s, avail=%d",
  desc  = SYSTEM_ISSUE)


# cherokee/logger_*.c
#
e('LOGGER_NO_KEY',
  title = "Logger: No '%s' log has been defined.",
  desc  = BROKEN_CONFIG)

e('LOGGER_NO_WRITER',
  title = "Logger writer type is required.",
  desc  = BROKEN_CONFIG)

e('LOGGER_WRITER_UNKNOWN',
  title = "Unknown logger writer type '%s'",
  desc  = BROKEN_CONFIG)

e('LOGGER_WRITER_READ',
  title = "Logger writer (%s): Could not read the filename.",
  desc  = "A property of the log writer is missing. Odds are you selected to write the output of the log into a file but you did not define it.")

e('LOGGER_WRITER_APPEND',
  title = "Could not open '%s' for appending",
  desc  = "This is probably related to the file permissions. Please make sure that it is writable for the user under which Cherokee is run.")

e('LOGGER_WRITER_ALLOC',
  title = "Allocation logger->max_bufsize %d failed.",
  desc  = "The system might have run out of memory.")

e('LOGGER_WRITER_PIPE',
  title = "Could not create pipe (errno=%d): ${errno}",
  desc  = SYSTEM_ISSUE)

e('LOGGER_WRITER_FORK',
  title = "Could not fork (errno=%d): ${errno}",
  desc  = SYSTEM_ISSUE)

e('LOGGER_X_REAL_IP_PARSE',
  title = "Could not parse X-Real-IP access list",
  desc  = "You must define an access list in order to activate the X-Real-IP support.")


# cherokee/logger_custom.c
#
e('LOGGER_CUSTOM_NO_TEMPLATE',
  title = "A template is needed for logging connections: %s",
  desc  = "Since you are trying to use a custom logging template, providing the template is mandatory.")

e('LOGGER_CUSTOM_TEMPLATE',
  title = "Could not parse custom log: '%s'",
  desc  = "The server found a problem while processing the logging template. Please ensure it is correct.")


# cherokee/fdpoll-epoll.c
#

e('FDPOLL_EPOLL_CTL_ADD',
  title = "epoll_ctl: ep_fd %d, fd %d: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('FDPOLL_EPOLL_CTL_DEL',
  title = "epoll_ctl: ep_fd %d, fd %d: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('FDPOLL_EPOLL_CTL_MOD',
  title = "epoll_ctl: ep_fd %d, fd %d: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('FDPOLL_EPOLL_CREATE',
  title = "epoll_create: %d: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('FDPOLL_EPOLL_CLOEXEC',
  title = "Could not set CloseExec to the epoll descriptor: fcntl: '${errno}'",
  desc  = SYSTEM_ISSUE)

# cherokee/fdpoll-port.c
#
e('FDPOLL_PORTS_FD_ASSOCIATE',
  title = "fd_associate: fd %d: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('FDPOLL_PORTS_ASSOCIATE',
  title = "port_associate: fd %d: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('FDPOLL_PORTS_GETN',
  title = "port_getn: '${errno}'",
  desc  = SYSTEM_ISSUE)


# cherokee/fdpoll-poll.c
#
e('FDPOLL_POLL_FULL',
  title = "The FD Poll is full",
  desc  = "The server reached the file descriptor limit. This usaully happens when many simultaneous connections are kept open. Try to increase this limit.",
  admin = "/advanced#Resources-2")

e('FDPOLL_POLL_DEL',
  title = "Could not remove fd %d (idx=%d) from the poll",
  desc  = CODING_BUG)


# cherokee/fdpoll-kqueue.c
#
e('FDPOLL_KQUEUE',
  title = "kevent returned: '${errno}'",
  desc  = SYSTEM_ISSUE)


# cherokee/gen_evhost.c
#
e('GEN_EVHOST_TPL_DROOT',
  title = "EvHost needs a 'tpl_document_root property'",
  desc  = BROKEN_CONFIG)

e('GEN_EVHOST_PARSE',
  title = "EvHost: Could not parse template '%s'",
  desc  = "Could not parse the template definining how virtual servers are located. You need to re-define the Dynamic Document Root for your Advanced Virtual Hosting.")


# cherokee/vrule_*.c
#
e('VRULE_NO_PROPERTY',
  title = "Virtual Server Rule prio=%d needs a '%s' property",
  desc  = BROKEN_CONFIG)


# cherokee/vrule_target_ip.c
#
e('VRULE_TARGET_IP_PARSE',
  title = "Could not parse 'to' entry: '%s'",
  desc  = BROKEN_CONFIG)


# cherokee/vrule_rehost.c
#
e('VRULE_REHOST_NO_DOMAIN',
  title = "Virtual Server '%s' regex vrule needs a 'domain' entry",
  desc  = BROKEN_CONFIG)


# cherokee/rule_*.c
#
e('RULE_NO_PROPERTY',
  title = "Rule prio=%d needs a '%s' property",
  desc  = BROKEN_CONFIG)


# cherokee/rule_request.c
#
e('RULE_REQUEST_NO_TABLE',
  title = "Could not access to the RegEx table",
  desc  = CODING_BUG)

e('RULE_REQUEST_NO_PCRE_PTR',
  title = "RegExp rule has null pcre",
  desc  = CODING_BUG)


# cherokee/rule_method.c
#
e('RULE_METHOD_UNKNOWN',
  title = "Could not recognize HTTP method '%s'",
  desc  = "The rule found an entry with an unsupported HTTP method. Probably the configuration file has been tampered with.")


# cherokee/rule_header.c
#
e('RULE_HEADER_UNKNOWN_HEADER',
  title = "Unknown header '%s'",
  desc  = "The rule found an entry with an unsupported header. Probably the configuration file has been tampered with.")

e('RULE_HEADER_UNKNOWN_TYPE',
  title = "Unknown type '%s'",
  desc  = "The rule found an entry with an unsupported type. Probably the configuration file has been tampered with.")


# cherokee/rule_from.c
#
e('RULE_FROM_ENTRY',
  title = "Could not parse 'from' entry: '%s'",
  desc  = "The entries of this rule must be either IP address or network masks. Both IPv4 and IPv6 addresses and masks are supported.")

# cherokee/rule_bind.c
#
e('RULE_BIND_PORT',
  title = "Rule prio=%d type='bind', invalid port='%s'",
  desc  = BROKEN_CONFIG)


# cherokee/server.c
#
e('SERVER_GROUP_NOT_FOUND',
  title = "Group '%s' not found in the system",
  desc  = "Seem like you've specified a wrong GID. Change the specified one or try to create it using the addgroup/groupadd command.",
  admin = "/general#Permissions-3")

e('SERVER_USER_NOT_FOUND',
  title = "User '%s' not found in the system",
  desc  = "Looks like you've specified a wrong UID. Either change the specified one or try to create it using the adduser/useradd command.",
  admin = "/general#Permissions-3")

e('SERVER_THREAD_IGNORE',
  title = "Ignoring thread_policy entry '%s'",
  desc  = "It looks like an error ocurred with the selected OS thread policy and it has been ignored. Once a valid one is selected, the issue will be fixed.",
  admin = "/advanced#Resources-2")

e('SERVER_THREAD_POLICY',
  title = "Unknown thread policy '%s'",
  desc  = "The specified OS thread policy is unknown. You should try re-selecting one.",
  admin = "/advanced#Resources-2")

e('SERVER_TOKEN',
  title = "Unknown server token '%s'",
  desc  = "An incorrect server token was specified. Please choose one that is available in you Network behavior settings.",
  admin = "/general")

e('SERVER_POLLING_UNRECOGNIZED',
  title = "Polling method '%s' has not been recognized",
  desc  = "An incorrect polling method was specified. Please try to fix that in your advanced settings.",
  admin = "/advanced#Connections-1")

e('SERVER_POLLING_UNSUPPORTED',
  title = "Polling method '%s' is not supported by this OS",
  desc  = "The specified polling method does not work on your platform. Please try to choose another one in your advanced settings.",
  admin = "/advanced#Connections-1")

e('SERVER_POLLING_UNKNOWN',
  title = "Unknown polling method '%s'",
  desc  = "An incorrect polling method was specified. Please try to fix that in your advanced settings.",
  admin = "/advanced#Connections-1")

e('SERVER_NO_BIND',
  title = "Not listening on any port.",
  desc  = "The web server needs to be associated to a TCP port. Please try to specify that in your general settings.",
  admin = "/general#Ports_to_listen-2")

e('SERVER_IGNORE_TLS',
  title   = "Ignoring TLS port %d",
  desc    = "No TLS backend is specified, but the configuration specifies a secure port and it is being ignored. Either enable a TLS backend or disable the TLS checkbox for the specified port.",
  admin   = "/general#Network-1",
  show_bt = False)

e('SERVER_TLS_DEFAULT',
  title = "TLS/SSL support required for 'default' Virtual Server.",
  desc  = "TLS/SSL support must be set up in the 'default' Virtual Server. Its certificate will be used by the server in case TLS SNI information is not provided by the client.")

e('SERVER_NO_CRYPTOR',
  title = "Virtual Server '%s' is trying to use SSL/TLS, but no Crypto engine is active.",
  desc  = "For a Virtual Server to use SSL/TLS, a Crypto engine must be available server-wide.")

e('SERVER_PARSE',
  title = "Server parser: Unknown key '%s'",
  desc  = BROKEN_CONFIG)

e('SERVER_INITGROUPS',
  title = "initgroups: Unable to set groups for user '%s' and GID %d",
  desc  = SYSTEM_ISSUE)

e('SERVER_SETGID',
  title = "cannot change group to GID %d, running with GID=%d",
  desc  = "Most probably you the server did not have enough permissions to change its execution group.")

e('SERVER_SETUID',
  title = "cannot change group to UID %d, running with UID=%d",
  desc  = "Most probably you the server did not have enough permissions to change its execution user.")

e('SERVER_GET_FDLIMIT',
  title = "Could not get File Descriptor limit",
  desc  = SYSTEM_ISSUE,
  debug = "poll_type = %d")

e('SERVER_FDS_SYS_LIMIT',
  title = "The server FD limit seems to be higher than the system limit",
  desc  = "The opened file descriptor limit of the server is %d, while the limit of the system is %d. This is an unlikely situation. You could try to raise the opened file descriptor limit of your system.")

e('SERVER_THREAD_POLL',
  title = "The FD limit of the thread is greater than the limit of the poll",
  desc  = "It seems that an internal server thread assumed a file descriptor limit of %d. However, its FD poll has a lower limit of %d descriptors. The limit has been reduced to the poll limit.")

e('SERVER_NEW_THREAD',
  title = "Could not create an internal server thread",
  desc  = "This is a extremely unusual error. For some reason the server could not create a thread while launching the server.",
  debug = "ret = %d")

e('SERVER_TLS_INIT',
  title = "cannot initialize TLS for '%s' virtual host",
  desc  = "This is usually caused by an error with a certificate or private key.")

e('SERVER_FD_SET',
  title   = "Unable to raise file descriptor limit to %d",
  desc    = SYSTEM_ISSUE,
  show_bt = False)

e('SERVER_FD_GET',
  title = "Unable to read the file descriptor limit of the system",
  desc  = SYSTEM_ISSUE)

e('SERVER_LOW_FD_LIMIT',
  title = "The number of available file descriptors is too low",
  desc  = "The number of available file descriptors: %d, is too low. At least there should be %d available. Please, try to raise your system file descriptor limit.")

e('SERVER_UID_GET',
  title = "Could not get information about the UID %d",
  desc  = SYSTEM_ISSUE)

e('SERVER_CHROOT',
  title = "Could not chroot() to '%s': '${errno}'",
  desc  = SYSTEM_ISSUE)

e('SERVER_CHDIR',
  title = "Could not chdir() to '%s': '${errno}'",
  desc  = SYSTEM_ISSUE)

e('SERVER_SOURCE',
  title = "Invalid Source entry '%s'",
  desc  = BROKEN_CONFIG)

e('SERVER_SOURCE_TYPE',
  title = "Source %d: An entry 'type' is required",
  desc  = BROKEN_CONFIG)

e('SERVER_SOURCE_TYPE_UNKNOWN',
  title = "Source %d has an unknown type: '%s'",
  desc  = BROKEN_CONFIG)

e('SERVER_VSERVER_PRIO',
  title = "Invalid Virtual Server entry '%s'",
  desc  = BROKEN_CONFIG)

e('SERVER_NO_VSERVERS',
  title = "No virtual hosts have been configured",
  desc  = "There should exist at least one virtual server.")

e('SERVER_NO_DEFAULT_VSERVER',
  title = "Lowest priority virtual server must be 'default'",
  desc  = "The lowest priority virtual server should be named 'default'.")

e('SERVER_FORK',
  title = "Could not fork()",
  desc  = SYSTEM_ISSUE)

e('SERVER_PANIC',
  title = "Could not execute the Panic handler: '%s', status %d",
  desc  = "Something happened with the server, and it felt panic. It tried to call an external program to report it to the administrator, but it failed.")


# cherokee/source_interpreter.c
#
e('SRC_INTER_NO_USER',
  title = "User '%s' not found in the system",
  desc  = "The server is configured to execute an interpreter as a different user. However, it seems that the user does not exist in the system.",
  admin = "/source/%d")

e('SRC_INTER_NO_GROUP',
  title = "Group '%s' not found in the system",
  desc  = "The server is configured to execute an interpreter as a different group. However, it seems that the group does not exist in the system.",
  admin = "/source/%d")

e('SRC_INTER_EMPTY_INTERPRETER',
  title = "There is a 'Interpreter Source' witout an interpreter.",
  desc  = "The server configuration defines an 'interpreter' information source that does not specify an interpreter.",
  admin = "/source/%d")

e('SRC_INTER_NO_INTERPRETER',
  title = "Could not find interpreter '%s'",
  desc  = "The server configuration refers to an interpreter that is not installed in this system.",
  admin = "/source/%d")

e('SRC_INTER_ENV_IN_COMMAND',
  title = "The command to launch the interpreter contains environment variables",
  desc  = "Please remove the environment variables from the command, and add them as such.",
  admin = "/source/%d",
  debug = "Command: %s")

e('SRC_INTER_SPAWN',
  title = "Could not spawn '%s'",
  desc  = SYSTEM_ISSUE)

e('SRC_INTER_SETUID',
  title = "Can't change setuid %d",
  desc  = SYSTEM_ISSUE)

e('SRC_INTER_SETGID',
  title = "Can't change setgid %d",
  desc  = SYSTEM_ISSUE)

e('SRC_INTER_CHROOT',
  title = "Could not chroot() to '%s'",
  desc  = SYSTEM_ISSUE)


# cherokee/config_reader.c
#
e('CONF_READ_ACCESS_FILE',
  title   = "Could not access file",
  desc    = "The configuration file '%s' could not be accessed. Most probably the server user does not have enough permissions to read it, or lacks search permission on the file path.",
  show_bt = False)

e('CONF_OPEN_DIR',
  title   = "Could not open directory",
  desc    = "Could not open directory '%s'. Please check the server user and file permissions.",
  show_bt = False)

e('CONF_READ_CHILDREN_SAME_NODE',
  title = "'%s' and '%s' as child of the same node",
  desc  = CODING_BUG)

e('CONF_READ_PARSE',
  title = "Parsing error",
  desc  = "The server could not parse the configuration. Something must be wrong with formation. At this stage the lexical is checked.",
  debug = "%s")


# cherokee/flcache.c
#
e('FLCACHE_CHOWN',
  title = "Could not chown the FLCache directory '%s' to user '%s' and group '%s'",
  desc  = SYSTEM_ISSUE)

e('FLCACHE_MKDIR',
  title = "Could not create the '%s' directory, or it doesn't have %s permissions",
  desc  = SYSTEM_ISSUE)

e('FLCACHE_MKDIRS',
  title = "Could not create the FLCache temporal directy neither under %s nor under %s, or it doesn't have %s permissions",
  desc  = SYSTEM_ISSUE)

e('FLCACHE_CREATE_FILE',
  title = "Could not create the '%s' cache object file: ${errno}",
  desc  = SYSTEM_ISSUE)


# cherokee/template.c
#
e('TEMPLATE_NO_TOKEN',
  title = "Token not found '%s'",
  desc  = "It seems that the template uses an undefined token.")


# cherokee/services-client.c
#
e('CLIENT_ALREADY_INIT',
  title   = "Could not initialise service client, already initialised.",
  desc    = CODING_BUG)

# cherokee/services-server.c
#
e('SERVER_ALREADY_INIT',
  title   = "Could not initialise service server, already initialised.",
  desc    = CODING_BUG)

e('SERVER_CANNOT_SOCKETPAIR',
  title   = "Could not create socket pair for service server: ${errno}",
  desc    = SYSTEM_ISSUE)

# cherokee/http.c
#
e('HTTP_UNKNOWN_CODE',
  title = "Unknown HTTP status code %d")


# cherokee/icons.c
#
e('ICONS_NO_DEFAULT',
  title = "A default icon is needed",
  desc  = "Please, specify a default icon. It is the icon that Cherokee will use whenever no other icon is used.",
  admin = "/general#Icons-4")

e('ICONS_ASSIGN_SUFFIX',
  title = "Could not assign suffix '%s' to file '%s'",
  desc  = UNKNOWN_CAUSE,
  admin = "/general#Icons-4")

e('ICONS_DUP_SUFFIX',
  title = "Duped suffix (case insensitive) '%s', pointing to '%s'",
  desc  = UNKNOWN_CAUSE,
  admin = "/general#Icons-4")


# cherokee/header.c
#
e('HEADER_EMPTY',
  title = "Calling cherokee_header_parse() with an empty header",
  desc  = CODING_BUG)

e('HEADER_NO_EOH',
  title = "Could not find the End Of Header",
  desc  = CODING_BUG,
  debug = "len=%d, buf=%s")

e('HEADER_TOO_MANY_CRLF',
  title = "Too many initial CRLF",
  desc  = CODING_BUG)

e('HEADER_ADD_HEADER',
  title = "Failed to store a header entry while parsing",
  desc  = CODING_BUG)


# cherokee/socket.c
#
e('SOCKET_NO_IPV6',
  title   = "IPv6 support is disabled. Configuring for IPv4 support only.",
  desc    = SYSTEM_ISSUE,
  admin   = "/general#Network-4",
  show_bt = False)

e('SOCKET_NEW_SOCKET',
  title = "Could not create socket: ${errno}",
  desc  = SYSTEM_ISSUE)

e('SOCKET_SET_LINGER',
  title = "Could not set SO_LINGER on fd=%d: ${errno}",
  desc  = CODING_BUG)

e('SOCKET_RM_NAGLES',
  title = "Could not disable Nagle's algorithm",
  desc  = SYSTEM_ISSUE)

e('SOCKET_NON_BLOCKING',
  title = "Could not set non-blocking, fd %d",
  desc  = CODING_BUG)

e('SOCKET_NO_SOCKET',
  title = "%s is not a socket",
  desc  = "The file is supposed to be a Unix socket, although it does not look like one.")

e('SOCKET_REMOVE',
  title = "Could not remove %s",
  desc  = "Could not remove the Unix socket because: ${errno}")

e('SOCKET_WRITE',
  title = "Could not write to socket: write(%d, ..): '${errno}'",
  desc  = CODING_BUG)

e('SOCKET_READ',
  title = "Could not read from socket: read(%d, ..): '${errno}'",
  desc  = CODING_BUG)

e('SOCKET_WRITEV',
  title = "Could not write a vector to socket: writev(%d, ..): '${errno}'",
  desc  = CODING_BUG)

e('SOCKET_CONNECT',
  title = "Could not connect: ${errno}",
  desc  = SYSTEM_ISSUE)

e('SOCKET_BAD_FAMILY',
  title = "Unknown socket family: %d",
  desc  = CODING_BUG)

e('SOCKET_SET_NODELAY',
  title = "Could not set TCP_NODELAY to fd %d: ${errno}",
  desc  = CODING_BUG)

e('SOCKET_RM_NODELAY',
  title = "Could not remove TCP_NODELAY from fd %d: ${errno}",
  desc  = CODING_BUG)

e('SOCKET_SET_CORK',
  title = "Could not set TCP_CORK to fd %d: ${errno}",
  desc  = CODING_BUG)

e('SOCKET_RM_CORK',
  title = "Could not set TCP_CORK from fd %d: ${errno}",
  desc  = CODING_BUG)


# cherokee/thread.c
#
e('THREAD_RM_FD_POLL',
  title = "Could not remove fd(%d) from fdpoll",
  desc  = CODING_BUG)

e('THREAD_HANDLER_RET',
  title = "Unknown ret %d from handler %s",
  desc  = CODING_BUG)

e('THREAD_OUT_OF_FDS',
  title = "Run out of file descriptors",
  desc  = "The server is under heavy load and it has run out of file descriptors. It can be fixed by raising the file descriptor limit and restarting the server.",
  admin = "/advanced")

e('THREAD_GET_CONN_OBJ',
  title = "Trying to get a new connection object",
  desc  = "Either the system run out of memory, or you've hit a bug in the code.")

e('THREAD_SET_SOCKADDR',
  title = "Could not set sockaddr",
  desc  = CODING_BUG)

e('THREAD_CREATE',
  title = "Could not create a system thread: '${errno}'",
  desc  = "This is a extremely unusual error. For some reason your system could not create a thread while launching the server. You might have hit some system restriction.",
  debug = "pthread_create() error = %d")


# cherokee/connection.c
#
e('CONNECTION_AUTH',
  title = "Unknown authentication method",
  desc  = BROKEN_CONFIG)

e('CONNECTION_LOCAL_DIR',
  title = "Could not build the local directory string",
  desc  = CODING_BUG)

e('CONNECTION_GET_VSERVER',
  title = "Could not get virtual server: '%s'",
  desc  = CODING_BUG)

e('CONNECTION_AUTH_CHECK',
  title = "Login failed in authentication",
  desc  = "Wrong username or password.")

e('CONNECTION_AUTH_GET_HEADER',
  title = "Authentication failed: could not parse the authentication config",
  desc  = BROKEN_CONFIG)


# cherokee/ncpus.c
#
e('NCPUS_PSTAT',
  title = "pstat_getdynamic() failed: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('NCPUS_HW_NCPU',
  title = "sysctl(CTL_HW:HW_NCPU) failed: '${errno}'",
  desc  = SYSTEM_ISSUE)

e('NCPUS_SYSCONF',
  title = "sysconf(_SC_NPROCESSORS_ONLN) failed: '${errno}'",
  desc  = SYSTEM_ISSUE)


# cherokee/init.c
#
e('INIT_CPU_NUMBER',
  title = "Could not figure the CPU/core number of your server. Read %d, set to 1")

e('INIT_GET_FD_LIMIT',
  title = "Could not get the file descriptor limit of your system",
  desc  = SYSTEM_ISSUE)


# cherokee/utils.c
#
e('UTIL_F_GETFL',
  title = "fcntl (F_GETFL, fd=%d, 0): ${errno}",
  desc  = CODING_BUG)

e('UTIL_F_SETFL',
  title = "fcntl (F_GETFL, fd=%d, flags=%d (+%s)): ${errno}",
  desc  = CODING_BUG)

e('UTIL_F_GETFD',
  title = "fcntl (F_GETFD, fd=%d, 0): ${errno}",
  desc  = CODING_BUG)

e('UTIL_F_SETFD',
  title = "fcntl (F_GETFD, fd=%d, flags=%d (+%s)): ${errno}",
  desc  = CODING_BUG)

e('UTIL_MKDIR',
  title = "Could not mkdir '%s' (UID %d): ${errno}",
  desc  = "Most probably there you have to adjust some permissions.")


# cherokee/avl.c
#
e('AVL_PREVIOUS',
  title = "AVL Tree inconsistency: Right child",
  desc  = CODING_BUG)

e('AVL_NEXT',
  title = "AVL Tree inconsistency: Left child",
  desc  = CODING_BUG)

e('AVL_BALANCE',
  title = "AVL Tree inconsistency: Balance",
  desc  = CODING_BUG)


# cherokee/buffer.c
#
e('BUFFER_NEG_ESTIMATION',
  title = "Buffer: Bad memory estimation. The format '%s' estimated a negative length: %d.",
  desc  = CODING_BUG)

e('BUFFER_NO_SPACE',
  title = "Buffer: No target memory. The format '%s' got a free size of %d (estimated %d).",
  desc  = CODING_BUG)

e('BUFFER_BAD_ESTIMATION',
  title = "Buffer: Bad estimation. Too few memory: '%s' -> '%s', esti=%d real=%d size=%d.",
  desc  = CODING_BUG)

e('BUFFER_AVAIL_SIZE',
  title = "Buffer: Bad estimation: Estimation=%d, needed=%d available size=%d: %s.",
  desc  = CODING_BUG)

e('BUFFER_OPEN_FILE',
  title = "Could not open the file: %s, ${errno}",
  desc  = "Please check that the file exists and the server has read access.")

e('BUFFER_READ_FILE',
  title = "Could not read from fd: read(%d, %d, ..) = ${errno}",
  desc  = "Please check that the file exists and the server has read access.")


# cherokee/plugin_loader.c
#
UNAVAILABLE_PLUGIN = """Either you are trying to use an unavailable
(uninstalled?) plugin, or there is a installation issue."""

e('PLUGIN_LOAD_NO_SYM',
  title = "Could not get simbol '%s': %s",
  desc  = INTERNAL_ISSUE)

e('PLUGIN_DLOPEN',
  title = "Something just happened while opening a plug-in file",
  desc  = "The operating system reported '%s' while trying to load '%s'.")

e('PLUGIN_NO_INIT',
  title = "The plug-in initialization function (%s) could not be found",
  desc  = CODING_BUG)

e('PLUGIN_NO_OPEN',
  title = "Could not open the '%s' module",
  desc  = UNAVAILABLE_PLUGIN)

e('PLUGIN_NO_INFO',
  title = "Could not access the 'info' entry of the %s plug-in",
  desc  = UNAVAILABLE_PLUGIN)


# cherokee/virtual_server.c
#
e('VSERVER_BAD_METHOD',
  title = "Unsupported method '%s'",
  admin = "/vserver/%d/rule/%d",
  desc  = "For some reason the configuration file is trying to use an invalid authentication method. Either the file has been tampered with, or you are using a legacy configuration from a system that was compiled with support for more authentication methods.")

e('VSERVER_TIME_MISSING',
  title = "Expiration time without a 'time' property",
  admin = "/vserver/%d/rule/%d",
  desc  = "The expiration time feature is being used but no amount of time has been specified. Either provide on or disable Expiration.")

e('VSERVER_RULE_UNKNOWN_KEY',
  title = "Virtual Server Rule, Unknown key '%s'",
  admin = "/vserver/%d/rule/%d",
  desc  = "Most probably you are using an old configuration file that contains a deprecated key. Loading and then saving it through Cherokee-Admin should update the old entries for you automatically.")

e('VSERVER_TYPE_MISSING',
  title = "Rule matches must specify a 'type' property",
  admin = "/vserver/%d/rule/%d",
  desc  = "For some reason the rule is incomplete. Try editing or recreating it within Cherokee-Admin.")

e('VSERVER_LOAD_MODULE',
  title = "Could not load rule module '%s'",
  admin = "/vserver/%d",
  desc  = "The server could not load a plug-in file. This might be due to some problem in the installation.")

e('VSERVER_BAD_PRIORITY',
  title = "Invalid priority '%s'",
  admin = "/vserver/%d",
  desc  = "For some reason your configuration file contains invalid priority values, which must be an integer higher than 0. Most likely it has been edited by hand and the value must be fixed manually or the rule has to be discarded.")

e('VSERVER_RULE_MATCH_MISSING',
  title = "Rules must specify a 'match' property",
  admin = "/vserver/%d/rule/%d",
  desc  = "For some reason there is an incomplete rule in your configuration file. Try locating it in Cherokee-Admin and fill in all the mandatory fields.")

e('VSERVER_MATCH_MISSING',
  title = "Virtual Server must specify a 'match' property",
  admin = "/vserver/%d#Host_Match-2",
  desc  = "Try filling in the fields under the 'Host Match' tab.")

e('VSERVER_UNKNOWN_KEY',
  title = "Virtual Server, Unknown key '%s'",
  admin = "/vserver/%d",
  desc  = "Most probably you are using an old configuration file that contains a deprecated key. Loading and then saving it through Cherokee-Admin should update the old entries for you automatically.")

e('VSERVER_NICK_MISSING',
  title = "Virtual Server  without a 'nick' property",
  admin = "/vserver/%d#Basics-1",
  desc  = "For some reason, a mandatory property is not present in your configuration. Fill in the 'Virtual Server nickname' field, under the 'Basics' tab.")

e('VSERVER_DROOT_MISSING',
  title = "Virtual Server  without a 'document_root' property",
  admin = "/vserver/%d#Basics-1",
  desc  = "You seem to have forgotten to provide a valid Document Root. This is the root path that contains the files and directories that will be made publicly available through the web server. It can be an empty path and even /dev/null, but it is a mandatory property.")

e('VSERVER_FLCACHE_UNKNOWN_POLICY',
  title = "Unknown Front-Line Cache caching policy: %s",
  admin = "/vserver/%d/rule/%d",
  desc  = BROKEN_CONFIG)


# cherokee/regex.c
#
e('REGEX_COMPILATION',
  title = "Could not compile <<%s>>: %s (offset=%d)",
  desc  = "For some reason, PCRE could not compile the regular expression. Please modify the regular expression in order to solve this problem.")


# cherokee/access.c
#
e('ACCESS_IPV4_MAPPED',
  title = "This IP '%s' is IPv6-mapped IPv6 address",
  desc  = "It can be solved by specifying the IP in IPv4 style: a.b.c.d, instead of IPv6 style: ::ffff:a.b.c.d style")

e('ACCESS_INVALID_IP',
  title = "The IP address '%s' seems to be invalid",
  desc  = "You must have made a mistake. Please, try to fix the IP and try again.")

e('ACCESS_INVALID_MASK',
  title = "The network mask '%s' seems to be invalid",
  desc  = "You must have made a mistake. Please, try to fix the IP and try again.")


# cherokee/bind.c
#
e('BIND_PORT_NEEDED',
  title = "A port entry is need",
  desc  = "It seems that the configuration file includes a port listening entry with the wrong format. It should contain one port specification, but it does not in this case.",
  admin = "/general#Ports_to_listen-2")

e('BIND_COULDNT_BIND_PORT',
  title = "Could not bind() port=%d (UID=%d, GID=%d)",
  desc  = "Most probably there is another web server listening to the same port. You will have to shut it down before launching Cherokee. It could also be a permissions issue as well. Remember that non-root user cannot listen to ports < 1024.",
  admin = "/general#Ports_to_listen-2")


# cherokee/handler_rrd.c
#
e('HANDLER_RENDER_RRD_EXEC',
  title = "Could not execute RRD command: %s",
  desc  = SYSTEM_ISSUE)

e('HANDLER_RENDER_RRD_EMPTY_REPLY',
  title = "RRDtool empty response",
  desc  = SYSTEM_ISSUE)

e('HANDLER_RENDER_RRD_MSG',
  title = "RRDtool replied an error message: %s",
  desc  = SYSTEM_ISSUE)

e('HANDLER_RENDER_RRD_INVALID_REQ',
  title = "Invalid request: %s",
  desc  = SYSTEM_ISSUE)


# cherokee/collector_rrd.c
#
e('COLLECTOR_COMMAND_EXEC',
  title = "Could not execute RRD command: %s",
  desc  = SYSTEM_ISSUE,
  admin = "/general#Network-1")

e('COLLECTOR_NEW_THREAD',
  title = "Could not create the RRD working thread: error=%d",
  desc  = SYSTEM_ISSUE)

e('COLLECTOR_NEW_MUTEX',
  title = "Could not create the RRD working mutex: error=%d",
  desc  = SYSTEM_ISSUE)


# cherokee/validator_mysql.c
#
e('VALIDATOR_MYSQL_HASH',
  title = "Validator MySQL: Unknown hash type: '%s'",
  desc  = CODING_BUG)

e('VALIDATOR_MYSQL_KEY',
  title = "Validator MySQL: Unknown key: '%s'",
  desc  = CODING_BUG)

e('VALIDATOR_MYSQL_USER',
  title = "MySQL validator: a 'user' entry is needed",
  desc  = "Make sure that a valid MySQL user-name has been provided.")

e('VALIDATOR_MYSQL_DATABASE',
  title = "MySQL validator: a 'database' entry is needed",
  desc  = "Make sure that a valid MySQL database-name has been provided.")

e('VALIDATOR_MYSQL_QUERY',
  title = "MySQL validator: a 'query' entry is needed",
  desc  = "Make sure that a MySQL query has been provided.")

e('VALIDATOR_MYSQL_SOURCE',
  title = "MySQL validator misconfigured: A Host or Unix socket is needed.",
  desc  = "Make sure that a working database host is specified for MySQL validation.")

e('VALIDATOR_MYSQL_NOCONN',
  title = "Unable to connect to MySQL server: %s:%d %s",
  desc  = "Most probably the MySQL server is down or you've mistyped a connetion parameter")


# cherokee/error_log.c
#
e('ERRORLOG_PARAM',
  title = "Unknown parameter type '%c'",
  desc  = "Accepted parameter are 's' and 'd'")

# cherokee/cryptor_libssl.c
#
e('SSL_NO_ENTROPY',
  title = "Not enough entropy in the pool",
  desc  = SYSTEM_ISSUE)

e('SSL_LOCKS',
  title = "Could not allocate the OpenSSL lock array",
  desc  = SYSTEM_ISSUE)

e('SSL_SOCKET',
  title = "Could not get the socket struct: %p",
  desc  = SYSTEM_ISSUE)

e('SSL_SRV_MATCH',
  title = "Servername did not match: '%s'",
  desc  = "A TLS negotiation using SNI is sending a domain name that does not match any of the available ones. This makes it impossible to present a certificate with a correct CA. Check the list of TLS enabled Virtual Servers if you expect otherwise.")

e('SSL_CHANGE_CTX',
  title = "Could not change the SSL context: servername='%s'",
  desc  = SYSTEM_ISSUE)

e('SSL_ALLOCATE_CTX',
  title = "OpenSSL: Could not allocate OpenSSL context",
  desc  = SYSTEM_ISSUE)

e('SSL_DH',
  title = "OpenSSL: could not configure Diffie-Hellman parameters",
  desc  = SYSTEM_ISSUE)

e('SSL_DH_LENGTH',
  title = "Ignoring unsupported TLS DH length: %d",
  desc  = "Supported explicit lengths are 2048 and 4096 bits; automatic selection is used instead.")

e('SSL_CIPHERSUITES',
  title = "OpenSSL: cannot set TLS 1.3 cipher suites '%s': %s",
  desc  = SYSTEM_ISSUE)

e('SSL_CIPHER',
  title = "OpenSSL: cannot set cipher list '%s': %s",
  desc  = SYSTEM_ISSUE)

e('SSL_CERTIFICATE',
  title = "OpenSSL: cannot use certificate file '%s':  %s",
  desc  = "An error occured while trying to load a certificate into the SSL context structure. Most likely the certificate file is wrong or has been corrupted.")

e('SSL_CERT_EXPIRED',
  title = "TLS certificate for virtual server '%s' has expired (subject '%s', not after %s)",
  desc  = "Clients will reject the certificate until it is replaced. The server keeps starting so an old certificate can still be diagnosed; rotate it and reload the configuration.")

e('SSL_CERT_NOT_YET_VALID',
  title = "TLS certificate for virtual server '%s' is not valid yet (subject '%s', not before %s)",
  desc  = "The certificate validity period starts in the future, so clients will reject it until then. Check the system clock and the certificate dates.")

e('SSL_CERT_EXPIRING',
  title = "TLS certificate for virtual server '%s' expires soon (subject '%s', not after %s)",
  desc  = "The certificate is valid for fewer than 30 days. Replace it and restart gracefully before it expires.")

e('SSL_CERT_NO_CHAIN',
  title = "TLS certificate file for virtual server '%s' contains no intermediate certificates (subject '%s', issuer '%s')",
  desc  = "The configured certificate is not self-signed and the file holds only the leaf certificate. Clients that do not fetch intermediates themselves will fail to build the chain. Append the intermediate certificates to the same PEM file.")

e('SSL_CHAIN_CERT_EXPIRED',
  title = "TLS certificate chain for virtual server '%s' contains an expired certificate (subject '%s', not after %s)",
  desc  = "A certificate loaded as part of the configured chain is no longer valid, so clients that build the chain to a root through it will reject the certificate.")

e('SSL_CHAIN_CERT_NOT_YET_VALID',
  title = "TLS certificate chain for virtual server '%s' contains a certificate that is not valid yet (subject '%s', not before %s)",
  desc  = "A certificate loaded as part of the configured chain is not valid until a future date. Check the system clock and the certificate dates.")

e('SSL_KEY',
  title = "OpenSSL: cannot use private key file '%s': %s",
  desc  = "An error occured while trying to load a private key the SSL context structure. Most likely the file is wrong or has been corrupted.")

e('SSL_KEY_MATCH',
  title = "OpenSSL: Private key does not match the certificate public key",
  desc  = "The private key must agree with the corresponding public key in the certificate associated with a specific SSL context. Double check both private key and certificate.")

e('SSL_KEY_PERMS',
  title = "Private key file '%s' is accessible by group or others",
  desc  = "Anyone who can read the private key can impersonate the server or the upstream client it authenticates. Restrict the file to its owner with chmod 0600. The server still starts.")

e('SSL_KEY_PASSWORD_FILE',
  title = "Cannot read the TLS private key password file '%s': %s",
  desc  = "The file configured with ssl_certificate_key_password_file must be a regular single-line file without group or other permissions (0600 or stricter), readable by the user running the server. The passphrase is read before chroot and setuid, used only to load the key and wiped afterwards.")

e('SSL_KEY_PASSWORD_NEEDED',
  title = "Private key file '%s' is encrypted and no password file is configured",
  desc  = "Set ssl_certificate_key_password_file on the virtual server to the path of a file (0600) holding the passphrase. Cherokee never prompts on a terminal.")

e('SSL_CA_READ',
  title = "OpenSSL: cannot read trusted CA list '%s': %s",
  desc  = "If this happens, CA certificates for verification purposes cannot be located. It is likely there is a problem with your private key.")

e('SSL_CA_LOAD',
  title = "SSL_load_client_CA_file '%s': %s",
  desc  = "A file of PEM formatted certificates should be read to extract data of the certificates found. It is likely there is a problem with your private key.")

e('SSL_CLIENT_CA_NEEDED',
  title = "TLS client certificate verification requires a CA list file (vserver '%s')",
  desc  = "Configure ssl_ca_list_file or disable client certificate validation for the virtual server.")

e('SSL_CLIENT_CA',
  title = "OpenSSL: cannot load the trusted CA '%s' for upstream TLS: %s",
  desc  = "The tls_ca_file of a source must be a PEM file with CA certificates or a hashed CA directory.")

e('SSL_CLIENT_CERT',
  title = "OpenSSL: cannot use upstream client certificate file '%s': %s",
  desc  = "The tls_client_cert of a source must be a PEM file with the client certificate and its chain.")

e('SSL_CLIENT_KEY',
  title = "OpenSSL: cannot use upstream client private key file '%s': %s",
  desc  = "The tls_client_key of a source must be an unencrypted PEM private key matching the client certificate.")

e('SSL_CLIENT_KEY_MATCH',
  title = "OpenSSL: upstream client private key does not match its certificate",
  desc  = "The tls_client_key of a source must match the public key of the certificate configured with tls_client_cert.")

e('SSL_CLIENT_CERT_PAIR',
  title = "Upstream TLS client certificate and key must be configured together",
  desc  = "Set both tls_client_cert and tls_client_key on the source, or neither of them.")

e('SSL_CLIENT_VERIFY_UNSUPPORTED',
  title = "Upstream TLS certificate verification requires OpenSSL 1.0.2 or newer",
  desc  = "This build cannot verify the host name of an upstream TLS server. Upgrade OpenSSL or disable the check explicitly with tls_verify = 0.")

e('SOURCE_TLS_CRYPTOR',
  title = "Source '%s' uses TLS but its configuration or TLS backend failed",
  desc  = "Check the tls_* keys of the source and make sure a TLS backend is enabled with server!tls.")

e('SSL_SESSION_ID',
  title = "Unable to set SSL session-id context for '%s': %s",
  desc  = SYSTEM_ISSUE)

e('SSL_SNI',
  title = "Could not activate TLS SNI for '%s': %s",
  desc  = "It looks like Cherokee was compiled with TLS SNI support. However, it is currently using a SSL library (libssl/openssl) without TLS SNI support, and thus SNI is disabled.")

e('SSL_CONNECTION',
  title = "OpenSSL: Unable to create a new SSL connection from the SSL context: %s",
  desc  = SYSTEM_ISSUE)

e('SSL_FD',
  title = "OpenSSL: cannot set fd(%d): %s",
  desc  = SYSTEM_ISSUE)

e('SSL_HANDSHAKE',
  title = "TLS handshake failed (%s): %s",
  desc  = SYSTEM_ISSUE)

e('SSL_HANDSHAKE_PROTOCOL',
  title = "TLS handshake failed, protocol mismatch (%s): %s",
  desc  = "The client and the server could not agree on a TLS version, or the client did not speak TLS on a TLS port. Protocol versions are a server-wide setting.")

e('SSL_HANDSHAKE_ALPN',
  title = "TLS handshake failed, ALPN negotiation failed (%s): %s",
  desc  = "The peer did not accept HTTP/1.1 through ALPN. Cherokee advertises HTTP/1.1 only, both as a server and towards TLS upstream sources, so a client or upstream that offers only other protocols (for example h2) is refused.")

e('SSL_HANDSHAKE_CIPHER',
  title = "TLS handshake failed, no shared cipher (%s): %s",
  desc  = "No cipher suite in common between the client and the server. Check the server-wide TLS 1.3 cipher suites and the per-virtual-server ssl_ciphers lists.")

e('SSL_HANDSHAKE_CERTIFICATE',
  title = "TLS handshake failed, certificate verification failed (%s): %s",
  desc  = "A certificate did not pass verification: the client certificate against the configured CA list, or the upstream server certificate against tls_ca_file and its host name.")

e('SSL_HANDSHAKE_EOF',
  title = "TLS handshake failed, connection closed (%s): %s",
  desc  = "The client closed the connection before the TLS handshake completed.")

e('SSL_HANDSHAKE_SUPPRESSED',
  title = "TLS handshake failures (%s) not logged: %d in the previous interval",
  desc  = "The same TLS handshake failure repeated more often than the log rate limit allows. Further occurrences are counted and reported once the interval rolls over.")

e('SSL_OCSP_CONFIG',
  title = "OCSP stapling disabled for vserver '%s': %s",
  desc  = "The OCSP responder could not be set up. Check ssl_ocsp_responder, the certificate chain and that the responder URL is a plain http:// URL. TLS handshakes of the virtual server continue without a stapled response.")

e('SSL_OCSP_FETCH',
  title = "OCSP stapling refresh failed for vserver '%s': %s",
  desc  = "The OCSP responder could not be reached or returned an unusable response. The previously stapled response, if it is still valid, keeps being served; otherwise handshakes continue without one. Failures of one virtual server are logged at most once every five minutes.")

e('SSL_OCSP_REVOKED',
  title = "OCSP responder reports the certificate of vserver '%s' as revoked",
  desc  = "The stapled response marks the server certificate as revoked, so clients that check it will reject the connection. Replace the certificate.")

e('SSL_OCSP_NO_TLS',
  title = "OCSP stapling is enabled for vserver '%s' but it has no TLS certificate configured",
  desc  = "ssl_ocsp_stapling has no effect on virtual servers that do not serve TLS. Configure ssl_certificate_file and ssl_certificate_key_file or disable ssl_ocsp_stapling.")

e('SSL_TICKET_KEY_CONFIG',
  title = "TLS ticket key configuration error: %s",
  desc  = "Check the server!tls!ticket_key_file and server!tls!ticket_key_generate settings. A configured ticket key file must exist, be a regular file holding exactly the number of random bytes the TLS library expects (48 for OpenSSL 1.x, 3.0 and LibreSSL; 80 for OpenSSL 3.2 and newer) and be usable by a TLS library that supports static ticket keys.")

e('SSL_TICKET_KEY_READ',
  title = "Cannot read the TLS ticket key file '%s': %s",
  desc  = "The file configured with server!tls!ticket_key_file must be a regular file holding exactly the random bytes the TLS library expects (for example the output of 'openssl rand 48', or 80 bytes on OpenSSL 3.2 and newer), readable by the user running the server. Set server!tls!ticket_key_generate to 1 to create it automatically when it is missing.")

e('SSL_TICKET_KEY_CREATE',
  title = "Cannot create the TLS ticket key file '%s': %s",
  desc  = "server!tls!ticket_key_generate creates the configured file with mode 0600 when it is missing. The file could not be created or linked into place; check that the directory exists and is writable by the user running the server.")

e('SSL_TICKET_KEY_PERMS',
  title = "TLS ticket key file '%s' is accessible by group or others",
  desc  = "Anyone who can read the ticket key can decrypt and forge session tickets. Restrict the file to its owner with chmod 0600.")

e('SSL_SESSION_TIMEOUT',
  title = "Invalid TLS session timeout '%s': it must be a positive number of seconds",
  desc  = "server!tls!session_timeout sets the session and ticket lifetime in seconds for TLS 1.2 and TLS 1.3. The default is 300.")

e('SSL_SW_DEFAULT',
  title = "SSL_write: unknown errno: ${errno}",
  desc  = SYSTEM_ISSUE)

e('SSL_SW_ERROR',
  title = "SSL_write (%d, ..) -> err=%d '%s'",
  desc  = SYSTEM_ISSUE)

e('SSL_SR_DEFAULT',
  title = "SSL_read: unknown errno: ${errno}",
  desc  = SYSTEM_ISSUE)

e('SSL_SR_ERROR',
  title = "OpenSSL: SSL_read (%d, ..) -> err=%d '%s'",
  desc  = SYSTEM_ISSUE)

e('SSL_CREATE_CTX',
  title = "OpenSSL: Unable to create a new SSL context: %s",
  desc  = SYSTEM_ISSUE)

e('SSL_SNI_SRV',
  title = "OpenSSL: Could not set SNI server name: %s",
  desc  = SYSTEM_ISSUE)

e('SSL_CONNECT',
  title = "OpenSSL: cannot connect: %s",
  desc  = SYSTEM_ISSUE)

e('SSL_GROUPS',
  title = "OpenSSL: cannot set TLS group list '%s': %s",
  desc  = "server!tls!groups must be a colon-separated list of key-exchange group names supported by the TLS library, such as X25519:P-256:P-384.")

e('SSL_GROUPS_UNSUPPORTED',
  title = "TLS group selection is not supported by the TLS library in use",
  desc  = "server!tls!groups requires a TLS library with group list support (OpenSSL 1.0.2 or newer, or LibreSSL). Remove the setting or rebuild with a supported TLS library.")

e('SSL_SECURITY_LEVEL',
  title = "Invalid TLS security level '%s': expected an integer from 0 to 5",
  desc  = "server!tls!security_level sets the OpenSSL security level for TLS handshakes. Valid values range from 0 (permissive) to 5 (strict); values outside that range or non-numeric values abort startup.")

e('SSL_SECURITY_LEVEL_UNSUPPORTED',
  title = "TLS security level configuration is not supported by the TLS library in use",
  desc  = "server!tls!security_level requires a TLS library with security level support (OpenSSL 1.1.0 or newer, or LibreSSL 3.8 or newer). Remove the setting or rebuild with a supported TLS library.")

e('SSL_DH_UNSUPPORTED',
  title = "Diffie-Hellman parameters are not supported by the TLS library in use",
  desc  = "This build links against a TLS library compiled without Diffie-Hellman support (OPENSSL_NO_DH). Remove server!tls!dh_param2048 and server!tls!dh_param4096 and explicit vserver!N!ssl_dh_length values, or rebuild with a TLS library that supports DH.")

e('HANDLER_STREAMING_RATE',
  title = "Invalid streaming 'rate' value '%s': expected a boolean (0 or 1)",
  desc  = "The streaming handler 'rate' property enables or disables media-aware bandwidth pacing. Set it to 0 or 1.")

e('HANDLER_STREAMING_RATE_FACTOR',
  title = "Invalid streaming 'rate_factor' value '%s': expected a number between 1.0 and 10.0",
  desc  = "The streaming handler 'rate_factor' property multiplies the media bitrate to compute the pacing rate. Values outside the range 1.0 to 10.0 abort configuration.")

e('HANDLER_STREAMING_RATE_BOOST',
  title = "Invalid streaming 'rate_boost' value '%s': expected a number between 0 and 600 seconds",
  desc  = "The streaming handler 'rate_boost' property sets the initial burst, in seconds of media, before pacing starts. Values outside the range 0 to 600 abort configuration.")

e('HANDLER_STREAMING_RATE_CAP',
  title = "Invalid streaming 'rate_cap' value '%s': expected an integer between 0 and 2147483647 bits/s",
  desc  = "The streaming handler 'rate_cap' property sets a hard per-connection bandwidth ceiling in bits per second, or 0 for no ceiling. Values outside the range 0 to 2147483647 abort configuration.")
e('ENCODER_BAD_LEVEL',
  title = "Invalid compression level '%s': expected an integer from 0 to 9",
  desc  = "The compression_level setting of the gzip or deflate encoder must be an integer from 0 (no compression) to 9 (best compression). Invalid values are rejected when the configuration is loaded.")

e('ENCODER_HEADER',
  title = "deflateSetHeader(): %s",
  desc  = SYSTEM_ISSUE)

e('ENCODER_BROTLI_QUALITY',
  title = "Invalid Brotli quality '%s': expected an integer from 0 to 11",
  desc  = "The quality setting of the brotli encoder must be an integer from 0 to 11. Invalid values are rejected when the configuration is loaded.")

e('ENCODER_BROTLI_LGWIN',
  title = "Invalid Brotli lgwin '%s': expected an integer from 10 to 24",
  desc  = "The lgwin setting of the brotli encoder must be an integer from 10 to 24. Invalid values are rejected when the configuration is loaded.")

e('ENCODER_BROTLI_INIT',
  title = "Brotli encoder initialization failed",
  desc  = SYSTEM_ISSUE)

e('ENCODER_BROTLI_PARAM',
  title = "Brotli encoder rejected a configuration parameter",
  desc  = SYSTEM_ISSUE)

e('ENCODER_BROTLI_ENCODE',
  title = "Brotli compression failed",
  desc  = SYSTEM_ISSUE)

e('ENCODER_ZSTD_LEVEL',
  title = "Invalid Zstandard level '%s'",
  desc  = "The level setting of the zstd encoder must be an integer within the range accepted by the linked libzstd (ZSTD_minCLevel() to ZSTD_maxCLevel()). Invalid values are rejected when the configuration is loaded.")

e('ENCODER_ZSTD_INIT',
  title = "Zstandard encoder initialization failed",
  desc  = SYSTEM_ISSUE)

e('ENCODER_ZSTD_ENCODE',
  title = "Zstandard compression failed: %s",
  desc  = SYSTEM_ISSUE)

e('HANDLER_SECDOWN_SECRET_PREVIOUS',
  title = "Handler secdownload has an empty secret_previous",
  desc  = "The secret_previous property is optional, but when present it must contain a non-empty string.")

e('HANDLER_SECDOWN_MAX_LIFETIME',
  title = "Invalid secdownload 'max_lifetime' value '%s': expected a non-negative integer number of seconds",
  desc  = "The max_lifetime property caps how far in the future a signed URL may expire. Set it to 0 to disable the cap.")

e('SERVICES_SPAWN_TOO_LARGE',
  title = "Service spawn request is too large",
  desc  = "The executable and argument list exceed the internal spawn message size limit.")

e('SRC_INTER_INVALID_COMMAND',
  title = "Invalid interpreter command: %s",
  desc  = "The interpreter command must be an executable path followed by arguments. Shell operators and unquoted metacharacters are not supported; quote literal characters with single or double quotes.",
  admin = "/source/%d")

e('SRC_INTER_COMMAND_TOO_LONG',
  title = "Interpreter command is too long",
  desc  = "The interpreter command and its arguments exceed the space available in the internal spawn message.",
  admin = "/source/%d")

e('SRC_INTER_NOT_EXECUTABLE',
  title = "Interpreter '%s' is not executable",
  desc  = "The server configuration refers to an interpreter that is not executable by the server process.",
  admin = "/source/%d")

e('SSL_PROVIDER',
  title = "OpenSSL: cannot load provider '%s': %s",
  desc  = "server!tls!providers lists OpenSSL providers to load at startup. A provider that cannot be loaded (missing module, unknown name, or a module the process cannot read) is a fatal configuration error. Check that the module is reachable through the system OpenSSL module path (OPENSSL_MODULES or openssl.cnf).")

e('SSL_PROVIDER_UNSUPPORTED',
  title = "TLS provider configuration is not supported by the TLS library in use",
  desc  = "server!tls!providers requires an OpenSSL 3.0 or newer library with the provider API. LibreSSL and OpenSSL 1.x builds have no provider support. Remove the setting or rebuild with a supported TLS library.")

e('HANDLER_FCGI_END_STATUS',
  title = "FastCGI application ended with status %d (protocol status %d)")

e('HANDLER_FCGI_PARAMS_SIZE',
  title = "FastCGI parameter exceeds the maximum record size")

e('HANDLER_FCGI_EOF',
  title = "FastCGI backend closed the connection before ending the request")
