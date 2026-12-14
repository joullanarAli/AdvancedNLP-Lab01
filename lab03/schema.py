from .embeddings import DIMENSIONS
INDICES = {'L1':'lab03_l1','L2':'lab03_l2'}

def mapping(level):
    fields = {k:{'type':'keyword'} for k in ('document_id','path','folder','content_hash')}
    fields.update(title={'type':'text'}, embedding={'type':'dense_vector','dims':DIMENSIONS,'index':True,'similarity':'cosine'})
    if level == 'L1':
        fields.update(description={'type':'text'},summary={'type':'text'},structure={'type':'text'},sections={'type':'object','enabled':False})
    elif level == 'L2':
        fields.update(fragment_id={'type':'keyword'},section_id={'type':'keyword'},text={'type':'text'},start_line={'type':'integer'},end_line={'type':'integer'},page={'type':'integer'})
    else:
        raise ValueError('Invalid level')
    return {'dynamic':'strict','properties':fields}

def ensure_indices(es):
    for level,name in INDICES.items():
        if not es.indices.exists(index=name):
            es.indices.create(index=name,mappings=mapping(level))
        elif es.indices.get_mapping(index=name)[name]['mappings']['properties'] != mapping(level)['properties']:
            raise ValueError(f'Incompatible existing index {name}; inspect mapping')
