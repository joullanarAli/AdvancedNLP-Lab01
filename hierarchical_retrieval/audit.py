import json
import os
from pathlib import Path
from elasticsearch import Elasticsearch
from .retrieval import Retrieval

if __name__=='__main__':
    result=Retrieval(Path('workspace'),Elasticsearch(os.getenv('ELASTIC_URL','http://localhost:9200'),request_timeout=30)).audit()
    target=Path('test_data/lab03_manifest.json'); target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result['manifest'],indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='manifest'}))
    print('Manifest:',target)
