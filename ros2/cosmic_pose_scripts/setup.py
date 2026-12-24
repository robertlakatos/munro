from pathlib import Path

from setuptools import find_packages, setup

PACKAGE = "cosmic_pose_scripts"

setup(
    name=PACKAGE,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{PACKAGE}"]),
        (f"share/{PACKAGE}", ["package.xml"]),
        (f"share/{PACKAGE}/scenarios", [str(path) for path in sorted(Path("scenarios").glob("*.yaml"))]),
    ],
    install_requires=["setuptools"],
    extras_require={"test": ["pytest"]},
    zip_safe=True,
    maintainer="TBD",
    maintainer_email="maintainer@example.com",
    description="Scripted pod poses and simulation clock for tests without Isaac Sim.",
    license="TBD",
    entry_points={"console_scripts": [f"pose_player = {PACKAGE}.pose_player:main"]},
)
