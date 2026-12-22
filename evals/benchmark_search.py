"""Benchmark real search API and retrieval components against local Twiggy Genie."""
import argparse, asyncio, json, os, statistics, sys, time, uuid
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sqlalchemy import text
from backend.app.core.database import get_engine, get_session_factory
from backend.app.services.embeddings import encode_texts
from backend.app.services.hybrid_search import _keyword_candidates,_vector_candidates,reciprocal_rank_fusion
from backend.app.core.config import get_settings

def summary(values, errors=0):
    vals=sorted(values); n=len(vals)
    return {"samples":n,"average_ms":statistics.mean(vals) if n else None,"median_ms":statistics.median(vals) if n else None,
        "p95_ms":vals[min(n-1,int(.95*n))] if n else None,"p99_ms":vals[min(n-1,int(.99*n))] if n>=100 else None,
        "p99_status":"available" if n>=100 else "not_reported: fewer than 100 samples","error_rate":errors/(n+errors) if n+errors else None}

async def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--api',default=os.getenv('PHASE2_API_URL','http://127.0.0.1:8021')); ap.add_argument('--sequential',type=int,default=100); ap.add_argument('--concurrent-per-user',type=int,default=1); args=ap.parse_args()
    queries=json.loads((ROOT/'evals/semantic_search_queries.json').read_text(encoding='utf-8'))['queries']
    async with httpx.AsyncClient(timeout=httpx.Timeout(30,connect=5)) as client:
        signup=await client.post(args.api+'/api/auth/signup',json={'email':f'benchmark-{uuid.uuid4().hex[:10]}@example.com','password':'benchmark-test-password','profile':{'diet':'nonveg','allergens':[],'city':'Bengaluru'}})
        signup.raise_for_status(); headers={'Authorization':'Bearer '+signup.json()['access_token']}
        # Warm the API/model and discard warm-up observations.
        warm=[]
        for i in range(5):
            t=time.perf_counter(); r=await client.get(args.api+'/api/dishes/search',params={'query':queries[i]},headers=headers); warm.append((time.perf_counter()-t)*1000)
        sequential=[]; errors=0
        for i in range(args.sequential):
            t=time.perf_counter()
            try:
                r=await client.get(args.api+'/api/dishes/search',params={'query':queries[i%len(queries)]},headers=headers)
                sequential.append((time.perf_counter()-t)*1000); errors += int(r.status_code>=400)
            except Exception: errors+=1
        async def hit(query):
            t=time.perf_counter()
            try:
                r=await client.get(args.api+'/api/dishes/search',params={'query':query},headers=headers)
                return (time.perf_counter()-t)*1000, r.status_code>=400
            except Exception: return None,True
        concurrency={}
        for users in (5,10):
            samples=await asyncio.gather(*(hit(queries[i%len(queries)]) for i in range(users*args.concurrent_per_user)))
            concurrency[str(users)]={"per_user":args.concurrent_per_user,**summary([x for x,e in samples if x is not None],sum(e for _,e in samples))}
    # Isolated retrieval-component timing samples (real database; query embedding/model warmed).
    session_factory=get_session_factory(); component={"keyword":[],"query_embedding":[],"vector_retrieval":[],"rrf":[]}
    for query in queries:
        with session_factory() as session:
            t=time.perf_counter(); kw=_keyword_candidates(session,query,None,80); component['keyword'].append((time.perf_counter()-t)*1000)
            t=time.perf_counter(); encode_texts([query]); component['query_embedding'].append((time.perf_counter()-t)*1000)
            t=time.perf_counter(); vec=_vector_candidates(session,query,80); component['vector_retrieval'].append((time.perf_counter()-t)*1000)
            t=time.perf_counter(); reciprocal_rank_fusion([kw,vec]); component['rrf'].append((time.perf_counter()-t)*1000)
    with get_engine().connect() as c:
        hnsw=c.execute(text("explain (analyze, buffers, costs off) select id from dishes where embedding is not null order by embedding <=> (select embedding from dishes where embedding is not null limit 1) limit 40")).scalars().all()
        gin=c.execute(text("explain (analyze, buffers, costs off) select id from dishes where to_tsvector('simple'::regconfig, coalesce(name,'') || ' ' || coalesce(description,'') || ' ' || coalesce(cuisine,'')) @@ plainto_tsquery('simple','biryani')")).scalars().all()
    settings=get_settings()
    report={"api":args.api,"warmup_ms":warm,"sequential_api":summary(sequential,errors),"concurrency":concurrency,
        "components":{key:summary(vals) for key,vals in component.items()},
        "model_initialization_cold_ms":component['query_embedding'][0] if component['query_embedding'] else None,
        "model_embedding_warm":summary(component['query_embedding'][1:]),"db_plans":{"hnsw_lines":hnsw,"gin_lines":gin},
        "candidate_limits":{"semantic_candidate_limit":settings.semantic_candidate_limit,"semantic_result_limit":settings.semantic_result_limit},
        "notes":["API requests invoke configured intent extraction; provider/network effects are included in end-to-end latency.","Cold model initialization means process-cold loading from the local Hugging Face cache; it does not include first-time model download."]}
    out=ROOT/'evals/search_latency_report.md'; out.write_text('# Search latency benchmark\n\n```json\n'+json.dumps(report,indent=2)+'\n```\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__': asyncio.run(main())
