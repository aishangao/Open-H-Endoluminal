from setuptools import setup

name = "openh_control"
setup(
    name=name,
    version="0.1.0",
    packages=[name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + name]),
        ("share/" + name, ["package.xml"]),
        ("share/" + name + "/launch", ["launch/control.launch.py"]),
        ("share/" + name + "/config", ["config/mechanism.json", "config/installation.yaml"]),
    ],
    install_requires=["setuptools", "numpy", "scipy", "pyserial", "PyYAML"],
    zip_safe=False,
    entry_points={"console_scripts": ["control_node = openh_control.control_node:main"]},
)
