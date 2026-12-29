"""
Contains the querying interface.

Starting with :class:`~tinydb.queries.Query` you can construct complex
queries:

>>> ((where('f1') == 5) & (where('f2') != 2)) | where('s').matches(r'^\\w+$')
(('f1' == 5) and ('f2' != 2)) or ('s' ~= ^\\w+$ )

Queries are executed by using the ``__call__``:

>>> q = where('val') == 5
>>> q({'val': 5})
True
>>> q({'val': 1})
False
"""

import re
from collections.abc import Mapping, Callable, Sequence
from operator import ge, gt, le, lt
from typing import Any, Union, Optional, NoReturn, Protocol

from .utils import freeze

__all__ = ('Query', 'QueryLike', 'where')


def is_sequence(obj):
    # Exclude str/bytes: they are iterable Sequences but document fields that
    # are strings should not match any/all as if they were char lists (#638).
    return isinstance(obj, Sequence) and not isinstance(obj, (str, bytes,
                                                              bytearray))


def _is_cacheable(cond: Any) -> bool:
    # A sub-query that is not cacheable has no hash to tell it apart from
    # other queries, so a query built on top of it can't be cached either
    return getattr(cond, 'is_cacheable', lambda: True)()


def _compare(value: Any, rhs: Any, op: Callable[[Any, Any], bool]) -> bool:
    # Incomparable field values, and custom ``__lt__``/``__le__``/``__gt__``/
    # ``__ge__`` implementations that raise a ``TypeError``, skip the document
    # instead of aborting the whole query, like the regex tests do for
    # non-string values (see issue #667).
    try:
        return op(value, rhs)
    except TypeError:
        return False


def _notest(_: Mapping) -> NoReturn:
    # Used to prevent empty queries from being evaluated. Defined at module
    # level (instead of as a closure in ``Query.__init__``) so ``Query``
    # objects stay picklable.
    raise RuntimeError('Empty query was evaluated')


class QueryLike(Protocol):
    """
    A typing protocol that acts like a query.

    Something that we use as a query must have two properties:

    1. It must be callable, accepting a `Mapping` object and returning a
       boolean that indicates whether the value matches the query, and
    2. it must have a stable hash that will be used for query caching.

    In addition, to mark a query as non-cacheable (e.g. if it involves
    some remote lookup) it needs to have a method called ``is_cacheable``
    that returns ``False``.

    This query protocol is used to make MyPy correctly support the query
    pattern that TinyDB uses.

    See also https://mypy.readthedocs.io/en/stable/protocols.html#simple-user-defined-protocols
    """
    def __call__(self, value: Mapping) -> bool: ...

    def __hash__(self) -> int: ...


class QueryInstance:
    """
    A query instance.

    This is the object on which the actual query operations are performed. The
    :class:`~tinydb.queries.Query` class acts like a query builder and
    generates :class:`~tinydb.queries.QueryInstance` objects which will
    evaluate their query against a given document when called.

    Query instances can be combined using logical OR and AND and inverted using
    logical NOT.

    In order to be usable in a query cache, a query needs to have a stable hash
    value with the same query always returning the same hash. That way a query
    instance can be used as a key in a dictionary.
    """

    def __init__(self, test: Callable[[Mapping], bool], hashval: Optional[tuple]):
        self._test = test
        if hashval is not None:
            try:
                hash(hashval)
            except TypeError:
                # Contains something we can't freeze (e.g. a numpy array) --
                # fall back to uncacheable rather than crash on first use.
                hashval = None
        self._hash = hashval

    def is_cacheable(self) -> bool:
        return self._hash is not None

    def __call__(self, value: Mapping) -> bool:
        """
        Evaluate the query to check if it matches a specified value.

        :param value: The value to check.
        :return: Whether the value matches this query.
        """
        return self._test(value)

    def __hash__(self) -> int:
        # We calculate the query hash by using the ``hashval`` object which
        # describes this query uniquely, so we can calculate a stable hash
        # value by simply hashing it
        return hash(self._hash)

    def __repr__(self):
        return 'QueryImpl{}'.format(self._hash)

    def __eq__(self, other: object):
        if isinstance(other, QueryInstance):
            return self._hash == other._hash

        return False

    # --- Query modifiers -----------------------------------------------------

    def __and__(self, other: 'QueryInstance') -> 'QueryInstance':
        # We use a frozenset for the hash as the AND operation is commutative
        # (a & b == b & a) and the frozenset does not consider the order of
        # elements
        if self.is_cacheable() and other.is_cacheable():
            hashval = ('and', frozenset([self._hash, other._hash]))
        else:
            hashval = None
        return QueryInstance(lambda value: self(value) and other(value), hashval)

    def __or__(self, other: 'QueryInstance') -> 'QueryInstance':
        # We use a frozenset for the hash as the OR operation is commutative
        # (a | b == b | a) and the frozenset does not consider the order of
        # elements
        if self.is_cacheable() and other.is_cacheable():
            hashval = ('or', frozenset([self._hash, other._hash]))
        else:
            hashval = None
        return QueryInstance(lambda value: self(value) or other(value), hashval)

    def __invert__(self) -> 'QueryInstance':
        hashval = ('not', self._hash) if self.is_cacheable() else None
        return QueryInstance(lambda value: not self(value), hashval)


class Query(QueryInstance):
    """
    TinyDB Queries.

    Allows building queries for TinyDB databases. There are two main ways of
    using queries:

    1) ORM-like usage:

    >>> User = Query()
    >>> db.search(User.name == 'John Doe')
    >>> db.search(User['logged-in'] == True)

    2) Classical usage:

    >>> db.search(where('value') == True)

    Note that ``where(...)`` is a shorthand for ``Query(...)`` allowing for
    a more fluent syntax.

    Besides the methods documented here you can combine queries using the
    binary AND and OR operators:

    >>> # Binary AND:
    >>> db.search((where('field1').exists()) & (where('field2') == 5))
    >>> # Binary OR:
    >>> db.search((where('field1').exists()) | (where('field2') == 5))

    Queries are executed by calling the resulting object. They expect to get
    the document to test as the first argument and return ``True`` or
    ``False`` depending on whether the documents match the query or not.
    """

    def __init__(self) -> None:
        # The current path of fields to access when evaluating the object
        self._path: tuple[Union[str, Callable], ...] = ()

        # Prevent empty queries to be evaluated
        super().__init__(
            test=_notest,
            hashval=(None,)
        )

    def __repr__(self):
        return '{}()'.format(type(self).__name__)

    def __hash__(self):
        return super().__hash__()

    def __getattr__(self, item: str):
        # Never intercept protocol lookups: ``copy``, ``pickle`` and
        # ``copyreg`` probe objects for special methods like ``__copy__``,
        # ``__deepcopy__`` or ``__setstate__`` and rely on getting an
        # ``AttributeError`` to fall back to their default implementations.
        # Returning a query path object for those names would make the
        # protocols call the query instead of the method, breaking copying
        # and unpickling of ``Query`` objects.
        if item.startswith('__') and item.endswith('__'):
            raise AttributeError(item)

        # Instances created without running ``__init__`` (e.g. by
        # ``copyreg.__newobj__`` while copying or unpickling) don't have
        # the internal attributes yet. Accessing ``self._path`` below would
        # re-enter ``__getattr__`` forever, so fail with the expected
        # ``AttributeError`` instead of recursing.
        if item in ('_path', '_test', '_hash') and item not in self.__dict__:
            raise AttributeError(item)

        return self._path_query(item)

    def __getitem__(self, item: str):
        # A different syntax for ``__getattr__``

        # We build the path query directly (instead of going through
        # ``__getattr__``) so the subscript syntax keeps working for any
        # field name, including dunder-like and internal-looking ones that
        # ``__getattr__`` refuses to intercept.
        return self._path_query(item)

    def _path_query(self, item: str) -> 'Query':
        # Generate a new query object with the new query path
        # We use type(self) to get the class of the current query in case
        # someone uses a subclass of ``Query``
        query = type(self)()

        # Now we add the accessed item to the query path ...
        query._path = self._path + (item,)

        # ... and update the query hash
        query._hash = ('path', query._path) if self.is_cacheable() else None

        return query

    def _generate_test(
            self,
            test: Callable[[Any], bool],
            hashval: Optional[tuple],
            allow_empty_path: bool = False
    ) -> QueryInstance:
        """
        Generate a query based on a test function that first resolves the query
        path.

        :param test: The test the query executes.
        :param hashval: The hash of the query or ``None`` if the query must
                        not be cached.
        :return: A :class:`~tinydb.queries.QueryInstance` object
        """
        if not self._path and not allow_empty_path:
            raise ValueError('Query has no path')

        def runner(value):
            try:
                # Resolve the path
                for part in self._path:
                    if isinstance(part, str):
                        value = value[part]
                    else:
                        value = part(value)
            except (KeyError, TypeError):
                return False
            else:
                # Perform the specified test
                return test(value)

        return QueryInstance(
            lambda value: runner(value),
            (hashval if self.is_cacheable() else None)
        )

    def __eq__(self, rhs: Any):
        """
        Test a dict value for equality.

        >>> Query().f1 == 42

        :param rhs: The value to compare against
        """
        return self._generate_test(
            lambda value: value == rhs,
            ('==', self._path, freeze(rhs))
        )

    def __ne__(self, rhs: Any):
        """
        Test a dict value for inequality.

        >>> Query().f1 != 42

        :param rhs: The value to compare against
        """
        return self._generate_test(
            lambda value: value != rhs,
            ('!=', self._path, freeze(rhs))
        )

    def __lt__(self, rhs: Any) -> QueryInstance:
        """
        Test a dict value for being lower than another value.

        >>> Query().f1 < 42

        :param rhs: The value to compare against
        """
        return self._generate_test(
            lambda value: _compare(value, rhs, lt),
            ('<', self._path, rhs)
        )

    def __le__(self, rhs: Any) -> QueryInstance:
        """
        Test a dict value for being lower than or equal to another value.

        >>> where('f1') <= 42

        :param rhs: The value to compare against
        """
        return self._generate_test(
            lambda value: _compare(value, rhs, le),
            ('<=', self._path, rhs)
        )

    def __gt__(self, rhs: Any) -> QueryInstance:
        """
        Test a dict value for being greater than another value.

        >>> Query().f1 > 42

        :param rhs: The value to compare against
        """
        return self._generate_test(
            lambda value: _compare(value, rhs, gt),
            ('>', self._path, rhs)
        )

    def __ge__(self, rhs: Any) -> QueryInstance:
        """
        Test a dict value for being greater than or equal to another value.

        >>> Query().f1 >= 42

        :param rhs: The value to compare against
        """
        return self._generate_test(
            lambda value: _compare(value, rhs, ge),
            ('>=', self._path, rhs)
        )

    def exists(self) -> QueryInstance:
        """
        Test for a dict where a provided key exists.

        >>> Query().f1.exists()
        """
        return self._generate_test(
            lambda _: True,
            ('exists', self._path)
        )

    def matches(self, regex: str, flags: int = 0) -> QueryInstance:
        """
        Run a regex test against a dict value (whole string has to match).

        >>> Query().f1.matches(r'^\\w+$')

        :param regex: The regular expression to use for matching
        :param flags: regex flags to pass to ``re.match``
        """
        def test(value):
            if not isinstance(value, str):
                return False

            return re.match(regex, value, flags) is not None

        # Include flags in the hash so queries that differ only by flags do not
        # share a Table query-cache entry (see issue #637).
        return self._generate_test(test, ('matches', self._path, regex, flags))

    def search(self, regex: str, flags: int = 0) -> QueryInstance:
        """
        Run a regex test against a dict value (only substring string has to
        match).

        >>> Query().f1.search(r'^\\w+$')

        :param regex: The regular expression to use for matching
        :param flags: regex flags to pass to ``re.search``
        """

        def test(value):
            if not isinstance(value, str):
                return False

            return re.search(regex, value, flags) is not None

        # Include flags in the hash so queries that differ only by flags do not
        # share a Table query-cache entry (see issue #637).
        return self._generate_test(test, ('search', self._path, regex, flags))

    def test(self, func: Callable[..., bool], *args) -> QueryInstance:
        """
        Run a user-defined test function against a field value.

        >>> def test_func(val):
        ...     return val == 42
        ...
        >>> Query().f1.test(test_func)

        .. warning::

            The test function provided needs to be deterministic (returning the
            same value when provided with the same arguments), otherwise this
            may mess up the query cache that :class:`~tinydb.table.Table`
            implements.

        :param func: The function to call, passing the field value as the first
                     argument
        :param args: Additional arguments to pass to the test function
        """
        return self._generate_test(
            lambda value: func(value, *args),
            ('test', self._path, func, tuple(freeze(arg) for arg in args))
        )

    def any(self, cond: Union[QueryInstance, list[Any]]) -> QueryInstance:
        """
        Check if a condition is met by any document in a list,
        where a condition can also be a sequence (e.g. list).

        >>> Query().f1.any(Query().f2 == 1)

        Matches::

            {'f1': [{'f2': 1}, {'f2': 0}]}

        >>> Query().f1.any([1, 2, 3])

        Matches::

            {'f1': [1, 2]}
            {'f1': [3, 4, 5]}

        :param cond: Either a query that at least one document has to match or
                     a list of which at least one document has to be contained
                     in the tested document.
        """
        if callable(cond):
            def test(value):
                return is_sequence(value) and any(cond(e) for e in value)

            hashval = (
                ('any', self._path, freeze(cond))
                if _is_cacheable(cond) else None
            )
        else:
            # Materialize the items up front: a generator would be consumed
            # by the first search and mutating the caller's list would change
            # the query while its hash stays the same. This mirrors one_of().
            items = list(cond)

            def test(value):
                return is_sequence(value) and any(e in items for e in value)

            hashval = (
                ('any', self._path, freeze(items))
                if _is_cacheable(cond) else None
            )

        return self._generate_test(lambda value: test(value), hashval)

    def all(self, cond: Union['QueryInstance', list[Any]]) -> QueryInstance:
        """
        Check if a condition is met by all documents in a list,
        where a condition can also be a sequence (e.g. list).

        >>> Query().f1.all(Query().f2 == 1)

        Matches::

            {'f1': [{'f2': 1}, {'f2': 1}]}

        >>> Query().f1.all([1, 2, 3])

        Matches::

            {'f1': [1, 2, 3, 4, 5]}

        :param cond: Either a query that all documents have to match or a list
                     which has to be contained in the tested document.
        """
        if callable(cond):
            def test(value):
                return is_sequence(value) and all(cond(e) for e in value)

            hashval = (
                ('all', self._path, freeze(cond))
                if _is_cacheable(cond) else None
            )
        else:
            # See any(): snapshot the items so the test and cache key agree.
            items = list(cond)

            def test(value):
                return is_sequence(value) and all(e in value for e in items)

            hashval = (
                ('all', self._path, freeze(items))
                if _is_cacheable(cond) else None
            )

        return self._generate_test(lambda value: test(value), hashval)

    def one_of(self, items: list[Any]) -> QueryInstance:
        """
        Check if the value is contained in a list or generator.

        >>> Query().f1.one_of(['value 1', 'value 2'])

        :param items: The list of items to check with
        """
        # Materialize the items up front: a generator would be consumed by
        # the first search, so later searches (e.g. after the query cache
        # was cleared) would silently match nothing, and the result would
        # even depend on the order documents are stored in. Copying a list
        # also keeps the query from changing if the caller mutates the
        # original list after building the query.
        items = list(items)

        return self._generate_test(
            lambda value: value in items,
            ('one_of', self._path, freeze(items))
        )

    def fragment(self, document: Mapping) -> QueryInstance:
        def test(value):
            if not isinstance(value, Mapping):
                # An empty fragment imposes no conditions on a resolved value.
                return not document

            for key in document:
                if key not in value or value[key] != document[key]:
                    return False

            return True

        return self._generate_test(
            lambda value: test(value),
            ('fragment', self._path, freeze(document)),
            allow_empty_path=True
        )

    def noop(self) -> QueryInstance:
        """
        Always evaluate to ``True``.

        Useful for having a base value when composing queries dynamically.
        """

        return QueryInstance(
            lambda value: True,
            ()
        )

    def map(self, fn: Callable[[Any], Any]) -> 'Query':
        """
        Add a function to the query path. Similar to __getattr__ but for
        arbitrary functions.
        """
        query = type(self)()

        # Now we add the callable to the query path ...
        query._path = self._path + (fn,)

        # ... and kill the hash - callable objects can be mutable, so it's
        # harmful to cache their results.
        query._hash = None

        return query

def where(key: str) -> Query:
    """
    A shorthand for ``Query()[key]``
    """
    return Query()[key]
