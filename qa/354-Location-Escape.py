from base import *

MARK = "q354"

CONF = """
vserver!1!rule!3540!match = directory
vserver!1!rule!3540!match!directory = /354_dir
vserver!1!rule!3540!handler = dirlist

vserver!1!rule!3541!match = directory
vserver!1!rule!3541!match!directory = /354_redir
vserver!1!rule!3541!handler = redir
vserver!1!rule!3541!handler!rewrite!1!show = 1
vserver!1!rule!3541!handler!rewrite!1!regex = (?s)^/(.*)$
vserver!1!rule!3541!handler!rewrite!1!substring = /354_dest/$1
"""


class TestEntry (TestBase):
    def __init__ (self, name, request, expected_content, forbidden_content):
        TestBase.__init__ (self, __file__)
        self.name              = name
        self.request           = request
        self.expected_error    = 301
        self.expected_content  = expected_content
        self.forbidden_content = forbidden_content


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Location: escaped control characters"
        self.conf           = CONF
        self.proxy_suitable = False

    def Prepare (self, www):
        self.Mkdir (www, "354_dir")

        # The trailing-slash redirection copies the decoded request path
        # into the Location header.
        self.Add (TestEntry (
            "Location: trailing-slash redirect",
            "GET /354_dir/x%0D%0AX-" + MARK + ":%20yes HTTP/1.0\r\n",
            "Location: /354_dir/x%0D%0AX-" + MARK + ": yes/\r\n",
            "\r\nX-" + MARK + ": yes/\r\n"))

        # The redir handler copies the decoded path through its rewrite
        # substitution into the Location header.
        self.Add (TestEntry (
            "Location: redir rewrite",
            "GET /354_redir/x%0D%0AX-" + MARK + ":%20yes HTTP/1.0\r\n",
            "Location: /354_dest/x%0D%0AX-" + MARK + ": yes\r\n",
            "\r\nX-" + MARK + ": yes\r\n"))

        # Ordinary paths, query strings and spaces must pass through
        # unchanged.
        self.Add (TestEntry (
            "Location: unchanged redirect",
            "GET /354_redir/plain?q=1&r=2 HTTP/1.0\r\n",
            "Location: /354_dest/plain?q=1&r=2\r\n",
            None))

        # Every control byte except NUL (which the request unescaper
        # replaces with a space) must be escaped, while the adjacent
        # printable boundaries stay untouched. The final byte is a
        # control character so the last escaped byte also borders CRLF.
        controls = "".join ("%%%02X" % value for value in range (1, 0x20))
        self.Add (TestEntry (
            "Location: control byte boundaries",
            "GET /354_redir/" + controls + "%20%7E%7F HTTP/1.0\r\n",
            "Location: /354_dest/" + controls + " ~%7F\r\n",
            None))
