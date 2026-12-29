#!/usr/bin/env python3

from setuptools import setup

setup (name         = "cherokee_pyscgi",
       version      = "1.16.1",
       description  = "Portable SCGI implementation",
       author       = "Alvaro Lopez Ortega",
       author_email = "alvaro@alobbs.com",
       url          = "http://www.cherokee-project.com/",
       license      = "BSD. Read LICENSE for details.",
       python_requires = '>=3.14',
       package_dir  = {'': 'CTK'},
       py_modules   = ['pyscgi'])
