#!/usr/bin/env python

import time
from setuptools import setup

r = 1
v = time.strftime("%Y%m%d%H%M")

projectname = "postoffice"

# os.system("./updateversion.sh") use Makefile!

setup(
  name=projectname,
  version=v,
  url=f"https://repo.zoidtechnologies.com/{projectname}/",
  author="zoidtechnologies.com",
  author_email=f"{projectname}@projects.zoidtechnologies.com",
  install_requires=["bbsengine6>=0.5.1.dev20261218164342", "cryptography>=41.0.0"],
  scripts=["bin/postoffice"],
  license="GPLv2",
  provides=[projectname,],
  long_description = """Postoffice -- a Cyrus-compatible IMAP client for shared mailboxes""",
  include_package_data = True
)
