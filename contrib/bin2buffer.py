#!/usr/bin/env python3

import os, sys

def print_block(info, length):
    print('ret = cherokee_buffer_add (buffer, \\\n' + info + ', ' + str(length) + ');')
    print('if (ret < ret_ok) return ret;\n')


print('ret = cherokee_buffer_ensure_size (buffer, %d);' % (os.path.getsize(sys.argv[1])))
print('if (ret < ret_ok) return ret;\n')

with open (sys.argv[1], "rb") as fp:
    cont = fp.read()

s   = ""
siz = 0
lin = ""
for c in cont:
    tmp = hex(c).replace("0x", "")
    if (len(tmp) < 2): tmp = "0"+tmp
    lin += "\\x"+ tmp

    siz += 1

    if (len(lin) > 75):
        s += '"%s"\n' % (lin)
        lin = ""

        if (siz > 127):
            print_block (s, siz)
            s   = ""
            siz = 0

s += '"%s"\n' % (lin)
print_block (s, siz)
