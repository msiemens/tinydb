import copy
import pickle
import re

import pytest

from tinydb.queries import Query, where


def test_no_path():
    with pytest.raises(ValueError):
        _ = Query() == 2


def test_path_exists():
    query = Query()['value'].exists()
    assert query == where('value').exists()
    assert query({'value': 1})
    assert not query({'something': 1})
    assert hash(query)
    assert hash(query) != hash(where('asd'))

    query = Query()['value']['val'].exists()
    assert query == where('value')['val'].exists()
    assert query({'value': {'val': 2}})
    assert not query({'value': 1})
    assert not query({'value': {'asd': 1}})
    assert not query({'something': 1})
    assert hash(query)
    assert hash(query) != hash(where('asd'))


def test_path_and():
    query = Query()['value'].exists() & (Query()['value'] == 5)
    assert query({'value': 5})
    assert not query({'value': 10})
    assert not query({'something': 1})
    assert hash(query)
    assert hash(query) != hash(where('value'))


def test_callable_in_path_with_map():
    double = lambda x: x + x
    query = Query().value.map(double) == 10
    assert query({'value': 5})
    assert not query({'value': 10})


def test_callable_in_path_with_chain():
    rekey = lambda x: {'y': x['a'], 'z': x['b']}
    query = Query().map(rekey).z == 10
    assert query({'a': 5, 'b': 10})


def test_eq():
    query = Query().value == 1
    assert query({'value': 1})
    assert not query({'value': 2})
    assert hash(query)

    query = Query().value == [0, 1]
    assert query({'value': [0, 1]})
    assert not query({'value': [0, 1, 2]})
    assert hash(query)


def test_ne():
    query = Query().value != 1
    assert query({'value': 0})
    assert query({'value': 2})
    assert not query({'value': 1})
    assert hash(query)

    query = Query().value != [0, 1]
    assert query({'value': [0, 1, 2]})
    assert not query({'value': [0, 1]})
    assert hash(query)


def test_lt():
    query = Query().value < 1
    assert query({'value': 0})
    assert not query({'value': 1})
    assert not query({'value': 2})
    assert hash(query)


def test_le():
    query = Query().value <= 1
    assert query({'value': 0})
    assert query({'value': 1})
    assert not query({'value': 2})
    assert hash(query)


def test_gt():
    query = Query().value > 1
    assert query({'value': 2})
    assert not query({'value': 1})
    assert hash(query)


def test_ge():
    query = Query().value >= 1
    assert query({'value': 2})
    assert query({'value': 1})
    assert not query({'value': 0})
    assert hash(query)


def test_comparison_skips_incomparable_values():
    # A field value of an unexpected type must not raise and stop the
    # whole search; the query skips the document instead, like the regex
    # tests do for non-string values (see issue #667)
    hostile = ({}, None, [1, 2], 'x')
    for value in hostile:
        doc = {'value': value}
        assert not (Query().value < 1)(doc)
        assert not (Query().value <= 1)(doc)
        assert not (Query().value > 1)(doc)
        assert not (Query().value >= 1)(doc)

    # A negated comparison matches the document whose value could not be
    # compared, because the comparison itself evaluates to False
    assert (~(Query().value < 1))({'value': {}})
    assert (~(Query().value < 1))({'value': 7})


def test_comparison_skips_incomparable_values_in_search():
    from tinydb import TinyDB
    from tinydb.storages import MemoryStorage

    db = TinyDB(storage=MemoryStorage)
    db.insert_multiple([{'f1': {}}, {'f1': 7}, {'f1': None}, {'f1': 2}])

    assert [d['f1'] for d in db.search(Query().f1 < 5)] == [2]
    assert [d['f1'] for d in db.search(Query().f1 >= 5)] == [7]


def test_or():
    query = (
            (Query().val1 == 1) |
            (Query().val2 == 2)
    )
    assert query({'val1': 1})
    assert query({'val2': 2})
    assert query({'val1': 1, 'val2': 2})
    assert not query({'val1': '', 'val2': ''})
    assert hash(query)


def test_and():
    query = (
            (Query().val1 == 1) &
            (Query().val2 == 2)
    )
    assert query({'val1': 1, 'val2': 2})
    assert not query({'val1': 1})
    assert not query({'val2': 2})
    assert not query({'val1': '', 'val2': ''})
    assert hash(query)


def test_not():
    query = ~ (Query().val1 == 1)
    assert query({'val1': 5, 'val2': 2})
    assert not query({'val1': 1, 'val2': 2})
    assert hash(query)

    query = (
            (~ (Query().val1 == 1)) &
            (Query().val2 == 2)
    )
    assert query({'val1': '', 'val2': 2})
    assert query({'val2': 2})
    assert not query({'val1': 1, 'val2': 2})
    assert not query({'val1': 1})
    assert not query({'val1': '', 'val2': ''})
    assert hash(query)


def test_has_key():
    query = Query().val3.exists()

    assert query({'val3': 1})
    assert not query({'val1': 1, 'val2': 2})
    assert hash(query)


def test_regex():
    query = Query().val.matches(r'\d{2}\.')

    assert query({'val': '42.'})
    assert not query({'val': '44'})
    assert not query({'val': 'ab.'})
    assert not query({'val': 155})
    assert not query({'val': False})
    assert not query({'': None})
    assert hash(query)

    query = Query().val.search(r'\d+')

    assert query({'val': 'ab3'})
    assert not query({'val': 'abc'})
    assert not query({'val': ''})
    assert not query({'val': True})
    assert not query({'': None})
    assert hash(query)

    query = Query().val.search(r'JOHN', flags=re.IGNORECASE)
    assert query({'val': 'john'})
    assert query({'val': 'xJohNx'})
    assert not query({'val': 'JOH'})
    assert not query({'val': 12})
    assert not query({'': None})
    assert hash(query)


def test_regex_flags_affect_hash_and_query_cache():
    """Flags must be part of the query hash so the table cache cannot mix results.

    See https://github.com/msiemens/tinydb/issues/637
    """
    from tinydb import TinyDB
    from tinydb.storages import MemoryStorage

    case_sensitive = Query().name.matches('john')
    case_insensitive = Query().name.matches('john', flags=re.IGNORECASE)

    assert case_sensitive._hash != case_insensitive._hash
    assert Query().name.search('john')._hash != \
        Query().name.search('john', flags=re.IGNORECASE)._hash

    db = TinyDB(storage=MemoryStorage)
    db.insert({'name': 'John'})
    db.insert({'name': 'johnny'})

    ignorecase_names = [d['name'] for d in db.search(case_insensitive)]
    sensitive_names = [d['name'] for d in db.search(case_sensitive)]

    assert ignorecase_names == ['John', 'johnny']
    assert sensitive_names == ['johnny']


def test_custom():
    def test(value):
        return value == 42

    query = Query().val.test(test)

    assert query({'val': 42})
    assert not query({'val': 40})
    assert not query({'val': '44'})
    assert not query({'': None})
    assert hash(query)

    def in_list(value, l):
        return value in l

    query = Query().val.test(in_list, tuple([25, 35]))
    assert not query({'val': 20})
    assert query({'val': 25})
    assert not query({'val': 30})
    assert query({'val': 35})
    assert not query({'val': 36})
    assert hash(query)


def test_custom_with_params():
    def test(value, minimum, maximum):
        return minimum <= value <= maximum

    query = Query().val.test(test, 1, 10)

    assert query({'val': 5})
    assert not query({'val': 0})
    assert not query({'val': 11})
    assert not query({'': None})
    assert hash(query)


def test_custom_with_unhashable_params():
    """Test that Query.test works when extra args contain lists or dicts."""

    def in_allowed(value, allowed):
        return value in allowed

    # list argument must not raise TypeError when hashing the query
    query = Query().val.test(in_allowed, [1, 2, 3])
    assert query({'val': 1})
    assert not query({'val': 4})
    assert hash(query)

    # dict argument must not raise TypeError when hashing the query
    def has_key(value, mapping):
        return value in mapping

    query2 = Query().val.test(has_key, {'a': 1, 'b': 2})
    assert query2({'val': 'a'})
    assert not query2({'val': 'c'})
    assert hash(query2)

    # identical args produce the same hash (cache key correctness)
    q_a = Query().val.test(in_allowed, [1, 2, 3])
    q_b = Query().val.test(in_allowed, [1, 2, 3])
    assert hash(q_a) == hash(q_b)

    # different args produce different hashes
    q_c = Query().val.test(in_allowed, [1, 2, 4])
    assert hash(q_a) != hash(q_c)

    # a dict nested inside an already-tuple arg must be frozen too
    def second_item_has_flag(value, pair):
        return pair[1].get('flag') == value

    query3 = Query().val.test(second_item_has_flag, (1, {'flag': 'x'}))
    assert query3({'val': 'x'})
    assert not query3({'val': 'y'})
    assert hash(query3)

    # args that stay unhashable even after freeze() (e.g. numpy arrays)
    # degrade to an uncacheable query instead of raising
    class Unhashable:
        __hash__ = None

    query4 = Query().val.test(lambda value, x: True, Unhashable())
    assert query4({'val': 1})
    assert not query4.is_cacheable()


def test_any():
    query = Query().followers.any(Query().name == 'don')

    assert query({'followers': [{'name': 'don'}, {'name': 'john'}]})
    assert not query({'followers': 1})
    assert not query({})
    assert hash(query)

    query = Query().followers.any(Query().num.matches('\\d+'))
    assert query({'followers': [{'num': '12'}, {'num': 'abc'}]})
    assert not query({'followers': [{'num': 'abc'}]})
    assert hash(query)

    query = Query().followers.any(['don', 'jon'])
    assert query({'followers': ['don', 'greg', 'bill']})
    assert not query({'followers': ['greg', 'bill']})
    assert not query({})
    assert hash(query)

    query = Query().followers.any([{'name': 'don'}, {'name': 'john'}])
    assert query({'followers': [{'name': 'don'}, {'name': 'greg'}]})
    assert not query({'followers': [{'name': 'greg'}]})
    assert hash(query)

    # String fields must not be treated as character sequences (issue #638)
    query = Query().name.any(['a', 'b'])
    assert not query({'name': 'abc'})
    assert not query({'name': 'a'})


def test_all():
    query = Query().followers.all(Query().name == 'don')
    assert query({'followers': [{'name': 'don'}]})
    assert not query({'followers': [{'name': 'don'}, {'name': 'john'}]})
    assert hash(query)

    query = Query().followers.all(Query().num.matches('\\d+'))
    assert query({'followers': [{'num': '123'}, {'num': '456'}]})
    assert not query({'followers': [{'num': '123'}, {'num': 'abc'}]})
    assert hash(query)

    query = Query().followers.all(['don', 'john'])
    assert query({'followers': ['don', 'john', 'greg']})
    assert not query({'followers': ['don', 'greg']})
    assert not query({})
    assert hash(query)

    query = Query().followers.all([{'name': 'jane'}, {'name': 'john'}])
    assert query({'followers': [{'name': 'john'}, {'name': 'jane'}]})
    assert query({'followers': [{'name': 'john'},
                                {'name': 'jane'},
                                {'name': 'bob'}]})
    assert not query({'followers': [{'name': 'john'}, {'name': 'bob'}]})
    assert hash(query)

    # String fields must not be treated as character sequences (issue #638)
    query = Query().name.all(['a', 'b'])
    assert not query({'name': 'abc'})


def test_has():
    query = Query().key1.key2.exists()
    str(query)  # This used to cause a bug...

    assert query({'key1': {'key2': {'key3': 1}}})
    assert query({'key1': {'key2': 1}})
    assert not query({'key1': 3})
    assert not query({'key1': {'key1': 1}})
    assert not query({'key2': {'key1': 1}})
    assert hash(query)

    query = Query().key1.key2 == 1

    assert query({'key1': {'key2': 1}})
    assert not query({'key1': {'key2': 2}})
    assert hash(query)

    # Nested has: key exists
    query = Query().key1.key2.key3.exists()
    assert query({'key1': {'key2': {'key3': 1}}})
    # Not a dict
    assert not query({'key1': 1})
    assert not query({'key1': {'key2': 1}})
    # Wrong key
    assert not query({'key1': {'key2': {'key0': 1}}})
    assert not query({'key1': {'key0': {'key3': 1}}})
    assert not query({'key0': {'key2': {'key3': 1}}})

    assert hash(query)

    # Nested has: check for value
    query = Query().key1.key2.key3 == 1
    assert query({'key1': {'key2': {'key3': 1}}})
    assert not query({'key1': {'key2': {'key3': 0}}})
    assert hash(query)

    # Test special methods: regex matches
    query = Query().key1.value.matches(r'\d+')
    assert query({'key1': {'value': '123'}})
    assert not query({'key2': {'value': '123'}})
    assert not query({'key2': {'value': 'abc'}})
    assert hash(query)

    # Test special methods: regex contains
    query = Query().key1.value.search(r'\d+')
    assert query({'key1': {'value': 'a2c'}})
    assert not query({'key2': {'value': 'a2c'}})
    assert not query({'key2': {'value': 'abc'}})
    assert hash(query)

    # Test special methods: nested has and regex matches
    query = Query().key1.x.y.matches(r'\d+')
    assert query({'key1': {'x': {'y': '123'}}})
    assert not query({'key1': {'x': {'y': 'abc'}}})
    assert hash(query)

    # Test special method: nested has and regex contains
    query = Query().key1.x.y.search(r'\d+')
    assert query({'key1': {'x': {'y': 'a2c'}}})
    assert not query({'key1': {'x': {'y': 'abc'}}})
    assert hash(query)

    # Test special methods: custom test
    query = Query().key1.int.test(lambda x: x == 3)
    assert query({'key1': {'int': 3}})
    assert hash(query)


def test_one_of():
    query = Query().key1.one_of(['value 1', 'value 2'])
    assert query({'key1': 'value 1'})
    assert query({'key1': 'value 2'})
    assert not query({'key1': 'value 3'})


def test_one_of_generator():
    # A generator must behave like the list it yields: evaluating the same
    # query repeatedly has to keep matching, no matter the order of the
    # tested values
    query = Query().key1.one_of(x for x in ['value 1', 'value 2'])
    assert query({'key1': 'value 1'})
    assert query({'key1': 'value 2'})
    assert query({'key1': 'value 1'})
    assert not query({'key1': 'value 3'})

    # Same for the reversed order: the generator must not be consumed by
    # the first evaluation
    query = Query().key1.one_of(x for x in ['value 1', 'value 2'])
    assert query({'key1': 'value 2'})
    assert query({'key1': 'value 1'})


def test_one_of_list_not_affected_by_caller_mutation():
    # Mutating the caller's list after building the query must not change
    # what the query matches (the hash is frozen at build time)
    items = ['value 1', 'value 2']
    query = Query().key1.one_of(items)
    items.append('value 3')
    assert query({'key1': 'value 1'})
    assert not query({'key1': 'value 3'})


def test_any_list_not_affected_by_caller_mutation():
    items = ['don', 'jon']
    query = Query().followers.any(items)
    assert query({'followers': ['don']})
    items.append('greg')
    assert not query({'followers': ['greg']})


def test_all_list_not_affected_by_caller_mutation():
    items = ['don', 'john']
    query = Query().followers.all(items)
    assert query({'followers': ['don', 'john']})
    items.append('greg')
    assert query({'followers': ['don', 'john']})


def test_any_generator_repeated_evaluation():
    query = Query().key1.any(x for x in ['value 1', 'value 2'])
    assert query({'key1': ['value 2']})
    assert query({'key1': ['value 2']})


def test_all_generator_repeated_evaluation():
    query = Query().key1.all(x for x in ['value 1', 'value 2'])
    assert not query({'key1': ['value 1']})
    assert not query({'key1': ['value 1']})


def test_hash():
    d = {
        Query().key1 == 2: True,
        Query().key1.key2.key3.exists(): True,
        Query().key1.exists() & Query().key2.exists(): True,
        Query().key1.exists() | Query().key2.exists(): True,
    }

    assert (Query().key1 == 2) in d
    assert (Query().key1.key2.key3.exists()) in d
    assert (Query()['key1.key2'].key3.exists()) not in d

    # Commutative property of & and |
    assert (Query().key1.exists() & Query().key2.exists()) in d
    assert (Query().key2.exists() & Query().key1.exists()) in d
    assert (Query().key1.exists() | Query().key2.exists()) in d
    assert (Query().key2.exists() | Query().key1.exists()) in d


def test_orm_usage():
    data = {'name': 'John', 'age': {'year': 2000}}

    User = Query()
    query1 = User.name == 'John'
    query2 = User.age.year == 2000
    assert query1(data)
    assert query2(data)


def test_repr():
    Fruit = Query()

    assert repr(Fruit) == "Query()"
    assert repr(Fruit.type == 'peach') == "QueryImpl('==', ('type',), 'peach')"


def test_subclass():
    # Test that a new query test method in a custom subclass is properly usable
    class MyQueryClass(Query):
        def equal_double(self, rhs):
            return self._generate_test(
                lambda value: value == rhs * 2,
                ('equal_double', self._path, rhs)
            )

    query = MyQueryClass().val.equal_double('42')

    assert query({'val': '4242'})
    assert not query({'val': '42'})
    assert not query({'': None})
    assert hash(query)


def test_noop():
    query = Query().noop()

    assert query({'foo': True})
    assert query({'foo': None})
    assert query({})


def test_equality():
    q = Query()
    assert (q.foo == 2) != 0
    assert (q.foo == 'yes') != ''


def test_empty_query_error():
    with pytest.raises(RuntimeError, match='Empty query was evaluated'):
        Query()({})


def test_fragment():
    query = Query().fragment({'a': 4, 'b': True})

    assert query({'a': 4, 'b': True, 'c': 'yes'})
    assert not query({'a': 4, 'c': 'yes'})
    assert not query({'b': True, 'c': 'yes'})
    assert not query({'a': 5, 'b': True, 'c': 'yes'})
    assert not query({'a': 4, 'b': 'no', 'c': 'yes'})


def test_fragment_with_path():
    query = Query().doc.fragment({'a': 4, 'b': True})

    assert query({'doc': {'a': 4, 'b': True, 'c': 'yes'}})
    assert not query({'a': 4, 'b': True, 'c': 'yes'})
    assert not query({'doc': {'a': 4, 'c': 'yes'}})


@pytest.mark.parametrize('value', [None, 7, 'kind', ['kind']])
def test_nonempty_fragment_skips_non_mappings(value):
    query = Query().meta.fragment({'kind': 'paper'})
    assert not query({'meta': value})


def test_fragment_search_with_mixed_field_types(db):
    db.insert_multiple([
        {'meta': None},
        {'meta': {'kind': 'report'}},
        {'meta': {'kind': 'paper', 'year': 2026}},
    ])

    assert db.search(where('meta').fragment({'kind': 'paper'})) == [
        {'meta': {'kind': 'paper', 'year': 2026}}
    ]


def test_empty_fragment_accepts_existing_field():
    query = Query().meta.fragment({})
    assert query({'meta': None})
    assert query({'meta': {}})
    assert not query({})


def test_fragment_with_path_hash():
    fragment = {'a': 4}
    query_x = Query().x.fragment(fragment)

    assert hash(query_x) != hash(Query().y.fragment(fragment))
    assert query_x != Query().y.fragment(fragment)
    assert hash(query_x) == hash(Query().x.fragment(fragment))
    assert query_x == Query().x.fragment(fragment)


def test_get_item():
    query = Query()['test'] == 1

    assert query({'test': 1})
    assert not query({'test': 0})


def test_query_copy():
    query = Query().value
    copied = copy.copy(query)

    assert copied is not query
    assert isinstance(copied, Query)
    assert copied._path == ('value',)
    assert (copied == 5)({'value': 5})
    assert not (copied == 5)({'value': 6})


def test_query_deepcopy():
    query = Query().value.nested
    copied = copy.deepcopy(query)

    assert copied is not query
    assert isinstance(copied, Query)
    assert copied._path == ('value', 'nested')
    assert (copied == 5)({'value': {'nested': 5}})
    assert not (copied == 5)({'value': {'nested': 6}})


def test_query_pickle_roundtrip():
    query = Query().value
    loaded = pickle.loads(pickle.dumps(query))

    assert isinstance(loaded, Query)
    assert loaded._path == ('value',)
    assert (loaded == 5)({'value': 5})
    assert not (loaded == 5)({'value': 6})


def test_query_dunder_probe():
    # ``copy``, ``pickle`` and friends probe objects for special methods
    # like ``__deepcopy__`` or ``__setstate__`` and rely on getting an
    # ``AttributeError`` to fall back to their default implementations.
    # ``__getattr__`` used to return a query path object for those names.
    assert not hasattr(Query().value, '__deepcopy__')
    assert not hasattr(Query().value, '__setstate__')
