#!/usr/bin/python
# coding: utf-8
import os

from setuptools import find_packages, setup

cur_dir = os.path.abspath(os.path.dirname(__file__))


def read(path):
    with open(path, "r") as _file:
        return _file.read()


def read_req(name):
    path = os.path.join(cur_dir, name)
    return [req.strip() for req in read(path).splitlines() if req.strip()]


version_ns = {}
version_path = os.path.join(cur_dir, "configure_vm_image", "_version.py")
version_content = read(version_path)
exec(version_content, {}, version_ns)


long_description = open("README.rst").read()
setup(
    name="configure-vm-image",
    version=version_ns["__version__"],
    description="This tool can be used for configuring virtual machine images.",
    long_description=long_description,
    long_description_content_type="text/x-rst",
    author="Rasmus Munk",
    author_email="code@munk0.dk",
    packages=find_packages(),
    data_files=[
        ("etc/configure-vm-image/res", ["res/configure-vm-template.xml.j2"]),
    ],
    url="https://github.com/ucphhpc/configure-vm-image",
    license="MIT",
    keywords=["Virtual Machine", "VM", "Images"],
    install_requires=read_req("requirements/local-requirements.txt"),
    extras_require={
        "prod": read_req("requirements/prod-requirements.txt"),
        "dev": read_req("requirements/dev-requirements.txt"),
    },
    entry_points={
        "console_scripts": [
            "configure-vm-image = configure_vm_image.cli.configure_image:cli",
        ],
        "corc.plugins": ["configure_vm_image=configure_vm_image"],
        "corc.plugins.cli": [
            "configure_vm_image=configure_vm_image.cli.corc:configure_vm_image_cli"
        ],
        "corc.plugins.configurer": [
            "configure_vm_image=configure_vm_image.configure:configure_vm_image"
        ],
    },
    classifiers=[
        "Intended Audience :: Developers",
        "Intended Audience :: System Administrators",
        "Programming Language :: Python",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
    ],
)
