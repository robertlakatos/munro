from setuptools import find_packages, setup

PACKAGE = "cosmic_viewer"

setup(
    name=PACKAGE,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{PACKAGE}"]),
        (f"share/{PACKAGE}", ["package.xml", "README.md"]),
        (f"share/{PACKAGE}/layouts", ["layouts/munro_demo.json"]),
    ],
    install_requires=["setuptools"],
    extras_require={"test": ["pytest"]},
    zip_safe=True,
    maintainer="TBD",
    maintainer_email="maintainer@example.com",
    description="Viewer of the Munro detector data: heat maps, summaries, neutron trail and a Foxglove layout.",
    license="TBD",
    entry_points={"console_scripts": [f"cosmic_viewer = {PACKAGE}.node:main"]},
)
