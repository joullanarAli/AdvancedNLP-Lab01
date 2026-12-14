"""Write-ahead intent for the inherited organizer's move/catalog gap."""
from pathlib import Path
import uuid
from .report_io import save, load
from hierarchical_retrieval.corpus import digest
from .identity import ingestion_id


def intent(root, source, destination, content_hash, confidence, reason):
    path=root/'artifacts'/'move-intents'/(ingestion_id(source,content_hash)+'.json')
    save(path,dict(source=source,destination=destination,hash=content_hash,confidence=confidence,reason=reason))
    return path


def reconcile(root, source, content_hash):
    path=root/'artifacts'/'move-intents'/(ingestion_id(source,content_hash)+'.json')
    if not path.exists(): return
    j=load(path); w=root/'workspace'; src=w/source; dst=w/j['destination']; catalog_path=w/'catalog.json'; rows=load(catalog_path)
    if src.exists(): return
    if not dst.resolve().is_relative_to(w/'data') or not dst.is_file() or digest(dst.read_bytes())!=content_hash: raise ValueError('Cannot reconcile move intent')
    matches=[e for e in rows if e['current_path']==j['destination'] or e.get('original_path')==source]
    if matches:
        if len(matches)!=1 or matches[0]['content_hash']!=content_hash or matches[0]['current_path']!=j['destination']: raise ValueError('Conflicting catalog entry')
    else:
        rows.append(dict(document_id=str(uuid.uuid5(uuid.NAMESPACE_URL,ingestion_id(source,content_hash))),original_path=source,current_path=j['destination'],title=dst.stem.replace('_',' ').title(),category=Path(j['destination']).parts[1],content_hash=content_hash,indexing_status='not_indexed',note='Recovered move intent',classification_confidence=j['confidence'],classification_reason=j['reason']))
        save(catalog_path,rows)
    path.unlink(missing_ok=True)
