from base import *

MAGIC = '<H1>xss</H1>'

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name = "Handler Error XSS after \\0"

        # The NUL and the markup are part of the malformed header block,
        # so the 400 page reflects them regardless of how the request is
        # segmented on the wire.  proxy_suitable is False because the
        # QA proxy would answer the malformed request with its own error
        # handler instead of exercising the origin's.
        self.expected_error    = 400
        self.proxy_suitable    = False
        self.request           = "GET / \r\n" +\
                                 "Connection: Keep-alive\r\n" +\
                                 "few\x00xx%s\r\n" % (MAGIC) +\
                                 "\r\n"
        self.forbidden_content = MAGIC
