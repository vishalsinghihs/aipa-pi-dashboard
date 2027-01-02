"""Versioned evidence bundles. No existing recording or output modified."""
from __future__ import annotations
import hashlib,io,json,uuid
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from flask import jsonify,send_from_directory
from . import sensefx_ml_data as data
ROOT=Path(__file__).resolve().parents[1]
def create(n,files,model=None):
    from joblib import dump
    import sklearn
    ident=uuid.uuid4().hex;folder=ROOT/'exports'/f'session{n}'/ident;folder.mkdir(parents=True)
    for name,content in files.items():
        if isinstance(content,str):content=content.encode()
        (folder/name).write_bytes(content)
    if model is not None:
        dump(model,folder/'model.joblib',compress=3)
        metadata=dict(sha256=hashlib.sha256((folder/'model.joblib').read_bytes()).hexdigest(),sklearn=sklearn.__version__,created=data.now())
        data.write_json(folder/'model_metadata.json',metadata)
    with ZipFile(folder/'evidence.zip','w',ZIP_DEFLATED,compresslevel=5) as z:
        for p in sorted(folder.iterdir()):
            if p.name!='evidence.zip' and p.is_file():z.write(p,p.name)
    return ident,f'/api/session/{n}/evidence/{ident}/evidence.zip'
def jbytes(obj):return json.dumps(obj,indent=2,allow_nan=False).encode()
def attach(bp,n):
    @bp.get(f'/api/session/{n}/evidence/<run_id>/<name>')
    def evidence_download(run_id,name):
        if not data.rid(run_id) or '/' in name or '..' in name or not name.endswith(('.csv','.json','.html','.py','.zip','.joblib')):raise data.Invalid('Invalid evidence path.')
        folder=ROOT/'exports'/f'session{n}'/run_id
        if not data.safe(folder/name):raise data.Invalid('Evidence file not found.')
        return send_from_directory(folder,name,as_attachment=True)
def model_load(n,ident):
    import joblib,sklearn
    if not data.rid(ident):raise data.Invalid('Invalid model identifier.')
    folder=ROOT/'exports'/f'session{n}'/ident;p=folder/'model.joblib';meta=folder/'model_metadata.json'
    # Only own server-generated models; no uploaded joblib/pickle input accepted.
    if not data.safe(p) or not data.safe(meta):raise data.Invalid('Train a model first or select a server-generated model.')
    m=data.jsonfile(meta)
    if m.get('sklearn')!=sklearn.__version__:raise data.Invalid('Scikit-learn version changed; retrain the model.')
    if hashlib.sha256(p.read_bytes()).hexdigest()!=m.get('sha256'):raise data.Invalid('Model file integrity check failed; retrain.')
    return joblib.load(p)
