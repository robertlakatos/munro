from setuptools import find_packages, setup

PACKAGE = "cosmic_emulator_node"

setup(
    name=PACKAGE,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{PACKAGE}"]),
        (f"share/{PACKAGE}", ["package.xml", "README.md"]),
    ],
    install_requires=["setuptools"],
    extras_require={"test": ["pytest"]},
    zip_safe=True,
    maintainer="TBD",
    maintainer_email="maintainer@example.com",
    description="ROS 2 wrapper of the Munro detector emulator.",
    license="TBD",
    entry_points={"console_scripts": [f"cosmic_emulator_node = {PACKAGE}.node:main"]},
)
