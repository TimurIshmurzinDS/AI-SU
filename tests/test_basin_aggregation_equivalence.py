from sqlalchemy import create_engine,text,bindparam
from scripts.verify_basin_observation_aggregation import OLD,production_sql


def test_duplicate_entity_units_null_dates_and_outside_members_are_preserved():
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE fact_observation(entity_id TEXT,parameter_id TEXT,unit TEXT,observation_date TEXT)'))
        values=[('a','flow','m3/s','2024-01-01'),('a','flow','m3/s','2024-01-02'),
                ('b','flow','m3/s',None),('a','flow','l/s','2023-12-01'),
                ('a','temperature',None,None),('b','temperature',None,None),
                ('outside','flow','m3/s','1900-01-01'),(None,'flow','m3/s','1800-01-01')]
        c.execute(text('INSERT INTO fact_observation VALUES(:e,:p,:u,:d)'),[dict(zip(('e','p','u','d'),v))for v in values])
        query=lambda sql:[dict(r)for r in c.execute(text(sql).bindparams(bindparam('ids',expanding=True)),{'ids':['a','b','empty'],'limit':201}).mappings()]
        old,new=query(OLD),query(production_sql())
        assert old==new
        flow=next(r for r in new if r['unit']=='m3/s')
        assert flow['records']==3 and flow['entities']==2
        null=next(r for r in new if r['unit']is None)
        assert null['records']==2 and null['first_date']is None and null['last_date']is None
