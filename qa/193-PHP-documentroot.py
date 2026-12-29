from base import *
import os
import tempfile
import weakref

DIR       = "php_dir_documentroot"
MAGIC     = '<a href="http://www.alobbs.com/">Alvaro</a>'
FORBIDDEN = 'This is a comment'

PHP_SCRIPT = """
<?php
   /* %s */
   echo '%s';
?>""" % (FORBIDDEN, MAGIC)

CONF = """
vserver!1!rule!1930!match = directory
vserver!1!rule!1930!match!directory = /%s
vserver!1!rule!1930!handler = common
vserver!1!rule!1930!document_root = %s
"""

class Test (TestBase):
    def __init__ (self):
        TestBase.__init__ (self, __file__)
        self.name              = "PHP: DocumentRoot directory"
        self.request           = "GET /%s/index.php HTTP/1.0\r\n" % (DIR)
        self.expected_error    = 200
        self.expected_content  = MAGIC
        self.forbidden_content = [FORBIDDEN, "<?php"]

    def Prepare (self, www):
        # Clean() runs between iterations. Keep this external root until
        # the original test object is released, including on early exit.
        root = tempfile.TemporaryDirectory(suffix="che193", delete=not self.keep_files)
        if not self.keep_files:
            weakref.finalize(self, root.cleanup)
        os.chmod(root.name, 0o755)
        self.WriteFile (root.name, "index.php", 0o444, PHP_SCRIPT)
        self.conf = CONF % (DIR, root.name)

    def Precondition (self):
        return os.path.exists (look_for_php())
