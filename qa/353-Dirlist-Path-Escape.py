from base import *

MARK = "q353"

CONF = """
vserver!1!rule!3530!match = directory
vserver!1!rule!3530!match!directory = /353_in
vserver!1!rule!3530!handler = redir
vserver!1!rule!3530!handler!rewrite!1!show = 0
vserver!1!rule!3530!handler!rewrite!1!regex = ^/(.*)$
vserver!1!rule!3530!handler!rewrite!1!substring = /353_list/subdir/

vserver!1!rule!3531!match = directory
vserver!1!rule!3531!match!directory = /353_list
vserver!1!rule!3531!handler = dirlist
"""


class TestEntry (TestBase):
    def __init__ (self, name, request, expected_content, forbidden_content):
        TestBase.__init__ (self, __file__)
        self.name              = name
        self.request           = request
        self.expected_error    = 200
        self.expected_content  = expected_content
        self.forbidden_content = forbidden_content


class Test (TestCollection):
    def __init__ (self):
        TestCollection.__init__ (self, __file__)
        self.name           = "Dirlist: escaped directory path"
        self.conf           = CONF
        self.proxy_suitable = True

    def Prepare (self, www):
        sub = self.Mkdir (www, "353_list/subdir")
        self.WriteFile (sub, "file353", 0o444, "353")
        sub = self.Mkdir (www, "353_list/<b>%s" % (MARK))
        self.WriteFile (sub, "file353_nested", 0o444, "353nested")

        # The internal redirection keeps the original request, which the
        # listing shows as its directory path.
        self.Add (TestEntry (
            "Dirlist: escaped rewritten directory path",
            "GET /353_in/%3Cb%3E" + MARK + "%3C/b%3E%26%22%27%23 HTTP/1.0\r\n",
            ["/353_in/&lt;b&gt;" + MARK + "&lt;/b&gt;&amp;&quot;&#39;&#35;",
             "file353"],
            ["/353_in/<b>" + MARK + "</b>&\"'#",
             "<b>" + MARK]))

        # Without a rewrite, the listing path comes from the decoded
        # request itself.
        self.Add (TestEntry (
            "Dirlist: escaped request directory path",
            "GET /353_list/%3Cb%3E" + MARK + "/ HTTP/1.0\r\n",
            ["/353_list/&lt;b&gt;" + MARK + "/",
             "file353_nested"],
            ["/353_list/<b>" + MARK + "/",
             "<b>" + MARK]))
