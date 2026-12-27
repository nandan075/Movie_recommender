# PostgreSQL fixture plans

Captured with 17.12 and 36 movies. Tiny tables cannot predict production performance.

~~~sql
EXPLAIN (ANALYZE, BUFFERS) SELECT title FROM "Movie" WHERE "canonicalId"=0 AND available
~~~
~~~
Seq Scan on "Movie"  (cost=0.00..1.45 rows=1 width=10) (actual time=0.011..0.015 rows=1 loops=1)
  Filter: (available AND ("canonicalId" = 0))
  Rows Removed by Filter: 35
  Buffers: shared hit=1
Planning:
  Buffers: shared hit=72
Planning Time: 5.583 ms
Execution Time: 0.026 ms
~~~

~~~sql
EXPLAIN (ANALYZE, BUFFERS) SELECT "movieId" FROM "ExternalMovieId" WHERE source='MOVIELENS' AND value='1'
~~~
~~~
Seq Scan on "ExternalMovieId"  (cost=0.00..2.20 rows=1 width=4) (actual time=0.009..0.012 rows=1 loops=1)
  Filter: ((source = 'MOVIELENS'::"Source") AND (value = '1'::text))
  Rows Removed by Filter: 79
  Buffers: shared hit=1
Planning:
  Buffers: shared hit=27
Planning Time: 0.077 ms
Execution Time: 0.018 ms
~~~

~~~sql
EXPLAIN (ANALYZE, BUFFERS) SELECT "canonicalId",title FROM "Movie" WHERE available ORDER BY "canonicalId" LIMIT 6
~~~
~~~
Limit  (cost=2.01..2.02 rows=6 width=14) (actual time=0.034..0.035 rows=6 loops=1)
  Buffers: shared hit=1
  ->  Sort  (cost=2.01..2.10 rows=36 width=14) (actual time=0.032..0.033 rows=6 loops=1)
        Sort Key: "canonicalId"
        Sort Method: top-N heapsort  Memory: 25kB
        Buffers: shared hit=1
        ->  Seq Scan on "Movie"  (cost=0.00..1.36 rows=36 width=14) (actual time=0.007..0.011 rows=36 loops=1)
              Filter: available
              Buffers: shared hit=1
Planning:
  Buffers: shared hit=11
Planning Time: 0.089 ms
Execution Time: 0.050 ms
~~~
