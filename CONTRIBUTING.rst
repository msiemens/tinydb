Contribution Guidelines
#######################

Whether reporting bugs, discussing improvements and new ideas or writing
extensions: Contributions to TinyDB are welcome! Here's how to get started:

1. Check for open issues or open a fresh issue to start a discussion around
   a feature idea or a bug
2. Fork `the repository <https://github.com/msiemens/tinydb/>`_ on GitHub,
   create a new branch off the `master` branch and start making your changes
   (known as `GitHub Flow <https://guides.github.com/introduction/flow/index.html>`_)
3. Write a test which shows that the bug was fixed or that the feature works
   as expected
4. Send a pull request and bug the maintainer until it gets merged and
   published :)

Development Setup
*****************

TinyDB requires Python 3.10 or newer. To work on it locally, clone your fork,
create a virtual environment and install the package in editable mode::

    $ git clone https://github.com/<your-username>/tinydb.git
    $ cd tinydb
    $ python -m venv .venv
    $ source .venv/bin/activate    # Linux / macOS
    $ .venv\Scripts\activate       # Windows
    $ pip install -e .

The test suite uses pytest and pytest-cov, and the documentation is built with
Sphinx. Install them with::

    $ pip install pytest pytest-cov sphinx

Run the tests from the repository root::

    $ pytest

To check the documentation locally, build the HTML docs and open
``docs/_build/html/index.html``::

    $ sphinx-build -b html docs docs/_build/html

Philosophy of TinyDB
********************

TinyDB aims to be simple and fun to use. Therefore two key values are simplicity
and elegance of interfaces and code. These values will contradict each other
from time to time. In these cases, try using as little magic as possible.
In any case don't forget documenting code that isn't clear at first glance.

Code Conventions
****************

In general the TinyDB source should always follow `PEP 8 <http://legacy.python.org/dev/peps/pep-0008/>`_.
Exceptions are allowed in well justified and documented cases. However we make
a small exception concerning docstrings:

When using multiline docstrings, keep the opening and closing triple quotes
on their own lines and add an empty line after it.

.. code-block:: python

    def some_function():
        """
        Documentation ...
        """

        # implementation ...

Version Numbers
***************

TinyDB follows the `SemVer versioning guidelines <http://semver.org/>`_.
This implies that backwards incompatible changes in the API will increment
the major version. So think twice before making such changes.

AI-Assisted Contributions
*************************

AI-generated code is fine if you have reviewed it yourself, understand it,
and can answer review questions about it. Don't submit output you haven't
read; that just offloads the actual work of reviewing onto others.

Write issues, pull request descriptions and review replies yourself. Using
AI to clean up grammar or wording is fine, pasting generated replies is
not. Two rough sentences of your own are worth a pound of AI-generated
filler.
