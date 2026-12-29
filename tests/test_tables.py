import re

import pytest

from tinydb import where


def test_next_id(db):
    db.truncate()

    assert db._get_next_id() == 1
    assert db._get_next_id() == 2
    assert db._get_next_id() == 3


def test_tables_list(db):
    db.table('table1').insert({'a': 1})
    db.table('table2').insert({'a': 1})

    assert db.tables() == {'_default', 'table1', 'table2'}


def test_one_table(db):
    table1 = db.table('table1')

    table1.insert_multiple({'int': 1, 'char': c} for c in 'abc')

    assert table1.get(where('int') == 1)['char'] == 'a'
    assert table1.get(where('char') == 'b')['char'] == 'b'


def test_multiple_tables(db):
    table1 = db.table('table1')
    table2 = db.table('table2')
    table3 = db.table('table3')

    table1.insert({'int': 1, 'char': 'a'})
    table2.insert({'int': 1, 'char': 'b'})
    table3.insert({'int': 1, 'char': 'c'})

    assert table1.count(where('char') == 'a') == 1
    assert table2.count(where('char') == 'b') == 1
    assert table3.count(where('char') == 'c') == 1

    db.drop_tables()

    assert len(table1) == 0
    assert len(table2) == 0
    assert len(table3) == 0


def test_caching(db):
    table1 = db.table('table1')
    table2 = db.table('table1')

    assert table1 is table2


def test_query_cache(db):
    query1 = where('int') == 1

    assert db.count(query1) == 3
    assert query1 in db._query_cache

    assert db.count(query1) == 3
    assert query1 in db._query_cache

    query2 = where('int') == 0

    assert db.count(query2) == 0
    assert query2 in db._query_cache

    assert db.count(query2) == 0
    assert query2 in db._query_cache


def test_query_cache_fragment_with_different_paths(db):
    table = db.table('table3')
    table.insert({'home': {'city': 'Paris'}, 'work': {'city': 'Rome'}})
    table.insert({'home': {'city': 'Rome'}, 'work': {'city': 'Paris'}})

    fragment = {'city': 'Paris'}
    home = where('home').fragment(fragment)
    work = where('work').fragment(fragment)

    # The cached result of one search must not be reused for the same
    # fragment on a different field
    assert [d.doc_id for d in table.search(home)] == [1]
    assert [d.doc_id for d in table.search(work)] == [2]
    assert [d.doc_id for d in table.search(home)] == [1]


def test_query_cache_with_mutable_callable(db):
    table = db.table('table')
    table.insert({'val': 5})

    mutable = 5
    increase = lambda x: x + mutable

    assert where('val').is_cacheable()
    assert not where('val').map(increase).is_cacheable()
    assert not (where('val').map(increase) == 10).is_cacheable()

    search = where('val').map(increase) == 10
    assert table.count(search) == 1

    # now `increase` would yield 15, not 10
    mutable = 10

    assert table.count(search) == 0
    assert len(table._query_cache) == 0


def test_query_cache_with_uncacheable_subquery(db):
    table = db.table('table')
    table.insert({'val': [{'x': 1}]})
    table.insert({'val': [{'x': 5}]})

    # the sub-query is uncacheable because of the callable in its path, so
    # the queries built from it must not be cached either
    for build in (where('val').any, where('val').all):
        first = build(where('x').map(lambda x: x) == 1)
        second = build(where('x').map(lambda x: x) == 5)

        assert not first.is_cacheable()
        assert not second.is_cacheable()
        assert table.search(first) == [{'val': [{'x': 1}]}]
        assert table.search(second) == [{'val': [{'x': 5}]}]

    assert len(table._query_cache) == 0


@pytest.mark.parametrize('as_argument', [False, True])
def test_query_test_with_uncacheable_subquery(db, as_argument):
    table = db.table('users')
    table.insert_multiple({'user': {'city': c}} for c in ('Rome', 'Paris'))

    def matches(value, condition):
        return condition(value)

    def build(condition):
        if as_argument:
            return where('user').test(matches, condition)
        return where('user').test(condition)

    # The second search must not reuse the result of the first one.
    for city in ('Rome', 'Paris'):
        query = build(where('city').map(str.lower) == city.lower())
        assert table.search(query) == [{'user': {'city': city}}]
    assert not table._query_cache

    cacheable = build(where('city') == 'Rome')
    assert table.count(cacheable) == 1
    assert cacheable in table._query_cache


def test_one_of_generator_survives_cache_clear(db):
    table = db.table('table')
    table.insert({'val': 1})
    table.insert({'val': 2})
    table.insert({'val': 3})

    # A generator used to be consumed by the first search, so after the
    # query cache was cleared (here by inserting) the same query silently
    # matched nothing
    query = where('val').one_of(x for x in [1, 2])
    assert table.search(query) == [{'val': 1}, {'val': 2}]

    table.insert({'val': 4})
    assert table.search(query) == [{'val': 1}, {'val': 2}]


def test_zero_cache_size(db):
    table = db.table('table3', cache_size=0)
    query = where('int') == 1

    table.insert({'int': 1})
    table.insert({'int': 1})

    assert table.count(query) == 2
    assert table.count(where('int') == 2) == 0
    assert len(table._query_cache) == 0


def test_query_cache_size(db):
    table = db.table('table3', cache_size=1)
    query = where('int') == 1

    table.insert({'int': 1})
    table.insert({'int': 1})

    assert table.count(query) == 2
    assert table.count(where('int') == 2) == 0
    assert len(table._query_cache) == 1


def test_lru_cache(db):
    # Test integration into TinyDB
    table = db.table('table3', cache_size=2)
    query = where('int') == 1

    table.search(query)
    table.search(where('int') == 2)
    table.search(where('int') == 3)
    assert query not in table._query_cache

    table.remove(where('int') == 1)
    assert not table._query_cache.lru

    table.search(query)

    assert len(table._query_cache) == 1
    table.clear_cache()
    assert len(table._query_cache) == 0


def test_table_is_iterable(db):
    table = db.table('table1')

    table.insert_multiple({'int': i} for i in range(3))

    assert [r for r in table] == table.all()


def test_table_name(db):
    name = 'table3'
    table = db.table(name)
    assert name == table.name

    with pytest.raises(AttributeError):
        table.name = 'foo'


def test_table_repr(db):
    name = 'table4'
    table = db.table(name)

    assert re.match(
        r"<Table name=\'table4\', total=0, "
        r"storage=<tinydb\.storages\.(MemoryStorage|JSONStorage) object at [a-zA-Z0-9]+>>",
        repr(table))


def test_truncate_table(db):
    db.truncate()
    assert db._get_next_id() == 1


def test_persist_table(db):
    db.table("persisted", persist_empty=True)
    assert "persisted" in db.tables()

    db.table("nonpersisted", persist_empty=False)
    assert "nonpersisted" not in db.tables()


def test_persist_empty_does_not_wipe_existing_data(tmpdir):
    """persist_empty must not clear documents already stored for the table.

    See https://github.com/msiemens/tinydb/issues/636
    """
    from tinydb import TinyDB

    path = str(tmpdir.join('db.json'))
    db = TinyDB(path)
    db.table('t').insert({'a': 1})
    db.close()

    db = TinyDB(path)
    assert 't' not in db._tables
    table = db.table('t', persist_empty=True)
    assert len(table) == 1
    assert table.all() == [{'a': 1}]
    db.close()
