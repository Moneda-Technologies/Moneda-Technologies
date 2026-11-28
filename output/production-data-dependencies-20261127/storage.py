from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent))
from inspect import capture

SCRIPT=r'''
import os,json,pathlib,datetime,collections,hashlib,stat
from pymongo import MongoClient
def emit(k,v):print(json.dumps({k:v},default=str),flush=True)
emit('utc',datetime.datetime.now(datetime.timezone.utc).isoformat())
config=pathlib.Path('/app/backend/app/config.py');root=config.resolve().parents[2]
emit('path_resolution_correction',dict(source_config_path=str(config),project_root=str(root),explanation='Config.env_path resolves relative paths against PROJECT_ROOT, not backend directory; supersedes preliminary file reconciliation in remote-mongodb.json'))
roots={k:(pathlib.Path(os.environ.get(k,str(root/d))) if pathlib.Path(os.environ.get(k,str(root/d))).is_absolute() else root/pathlib.Path(os.environ[k])).resolve() for k,d in [('UPLOAD_DIRECTORY','uploads'),('PDF_DIRECTORY','generated/quotations'),('DATA_DIRECTORY','data')]}
emit('storage_roots',dict((k,str(v)) for k,v in roots.items()))
for label,path in dict(roots,LEGACY_BACKEND_UPLOADS=root/'backend/uploads',LEGACY_BACKEND_PDFS=root/'backend/generated/quotations',APP_TEMPLATES=root/'templates',APP_BRAND=root/'frontend/public/brand').items():
 info=dict(path=str(path),exists=path.exists(),is_symlink=path.is_symlink());groups={};errors=0
 if path.is_dir():
  for p in path.rglob('*'):
   if not p.is_file() or p.is_symlink():continue
   try:
    s=p.stat();group=p.relative_to(path).parts[0] if len(p.relative_to(path).parts)>1 else '[root]'
    g=groups.setdefault(group,dict(files=0,bytes=0,newest_mtime_utc=None,oldest_mtime_utc=None));g['files']+=1;g['bytes']+=s.st_size;t=datetime.datetime.fromtimestamp(s.st_mtime,datetime.timezone.utc).isoformat();g['newest_mtime_utc']=max(g['newest_mtime_utc'] or t,t);g['oldest_mtime_utc']=min(g['oldest_mtime_utc'] or t,t)
   except OSError:errors+=1
 info.update(groups=groups,errors=errors);emit('directory_inventory',dict(label=label,**info))
client=MongoClient(os.environ['MONGODB_URI'],appname='MonedaReadOnlyStorageAudit',serverSelectionTimeoutMS=10000,socketTimeoutMS=12000,maxPoolSize=2,retryWrites=False);db=client[os.environ.get('MONGODB_DATABASE','moneda')];upload=roots['UPLOAD_DIRECTORY']
def check_path(value):
 if not value:return 'empty'
 p=(upload/str(value)).resolve()
 if not p.is_relative_to(upload):return 'outside-root'
 return 'present' if p.is_file() else 'missing'
counts=collections.Counter();statuses=collections.Counter()
for a in db.company_assets.find({}, {'_id':0,'category':1,'storage_path':1,'thumbnail_path':1,'workdrive_resource_id':1,'sync_status':1}):
 counts['records']+=1;counts['category_'+str(a.get('category'))]+=1;counts['storage_path_'+check_path(a.get('storage_path'))]+=1;counts['thumbnail_path_'+check_path(a.get('thumbnail_path'))]+=1;counts['workdrive_id_present']+=bool(a.get('workdrive_resource_id'));statuses[str(a.get('sync_status'))]+=1
emit('corrected_company_asset_reconciliation',dict(counts=counts,statuses=statuses))
counts=collections.Counter()
for row in db.users.find({}, {'_id':0,'signature_path':1,'photo_path':1,'profile_photo_path':1,'workdrive_photo_resource_id':1,'workdrive_signature_resource_id':1}):
 counts['users_scanned']+=1
 for field in ('signature_path','photo_path','profile_photo_path'):
  if row.get(field):counts[field+'_references']+=1;counts[field+'_'+check_path(row[field])]+=1
 for field in ('workdrive_photo_resource_id','workdrive_signature_resource_id'):counts[field+'_present']+=bool(row.get(field))
emit('corrected_profile_reconciliation',dict(counts))
for name in ('quotation_versions','order_versions'):
 rows=list(db[name].aggregate([{'$group':{'_id':{'user_status':'$workdrive_sync_status','company_status':'$workdrive_customer_sync_status'},'documents':{'$sum':1}}}],maxTimeMS=5000));emit('document_workdrive_sync_status',dict(collection=name,groups=rows))
client.close()
# File payloads never leave the container; store checksums under opaque path hashes.
files=[]
for label in ('UPLOAD_DIRECTORY','PDF_DIRECTORY'):
 for p in roots[label].rglob('*') if roots[label].is_dir() else []:
  if not p.is_file() or p.is_symlink():continue
  try:
   before=p.stat();h=hashlib.sha256()
   with p.open('rb') as f:
    for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
   after=p.stat();files.append(dict(root=label,relative_path_sha256=hashlib.sha256(str(p.relative_to(roots[label])).encode()).hexdigest(),bytes=before.st_size,mtime_ns=before.st_mtime_ns,sha256=h.hexdigest(),stable_during_read=before.st_size==after.st_size and before.st_mtime_ns==after.st_mtime_ns))
  except OSError as exc:emit('file_hash_error',dict(type=type(exc).__name__))
emit('persistent_file_checksums',files)
'''

HOST=r'''
import pathlib,json,datetime,subprocess,os,stat,collections
def emit(k,v):print(json.dumps({k:v},default=str),flush=True)
emit('utc',datetime.datetime.now(datetime.timezone.utc).isoformat())
for names in [('calculator-backend-1','calculator-frontend-1','calculator-mongo-1','calculator-redis-1')]:
 p=subprocess.run(['docker','inspect',*names],capture_output=True,text=True)
 if p.returncode==0:
  for c in json.loads(p.stdout):emit('mounts',dict(container=c['Name'],mounts=c['Mounts']))
volumes=subprocess.run(['docker','volume','ls','-q'],capture_output=True,text=True).stdout.split()
for name in volumes:
 if not name.startswith('calculator_'):continue
 p=subprocess.run(['docker','volume','inspect',name],capture_output=True,text=True)
 if p.returncode==0:
  d=json.loads(p.stdout)[0];emit('volume',dict(name=d['Name'],mountpoint=d['Mountpoint'],created=d.get('CreatedAt'),driver=d['Driver']))
base=pathlib.Path('/opt/apps/moneda/calculator')
for rel in ('uploads','generated','backups','data','templates','docker','deploy','output','tmp'):
 p=base/rel;counts=collections.Counter();latest=None;earliest=None
 if p.is_dir():
  for x in p.rglob('*'):
   if not x.is_file() or x.is_symlink():continue
   try:
    s=x.stat();counts['files']+=1;counts['bytes']+=s.st_size;t=datetime.datetime.fromtimestamp(s.st_mtime,datetime.timezone.utc).isoformat();latest=max(latest or t,t);earliest=min(earliest or t,t)
   except OSError:counts['errors']+=1
 emit('host_directory',dict(path=str(p),exists=p.exists(),counts=counts,newest_mtime_utc=latest,oldest_mtime_utc=earliest))
 for x in p.glob('*/manifest.json') if rel=='backups' and p.is_dir() else []:
  try:
   d=json.loads(x.read_text());emit('backup_manifest_safe_fields',dict(path=str(x),keys=sorted(d),database=d.get('database'),created_at=d.get('created_at'),timestamp=d.get('timestamp'),collection_counts=d.get('collection_counts') or d.get('before_counts') or d.get('before')))
  except Exception as exc:emit('backup_manifest_error',dict(type=type(exc).__name__))
for path in ('/var/backups','/backup','/backups','/opt/backups','/home/athul/backups','/root'):
 p=pathlib.Path(path)
 try:
  entries=list(p.iterdir());matches=[x.name for x in entries if any(w in x.name.lower() for w in ('mongo','moneda','backup','dump','snapshot'))];emit('backup_location_check',dict(path=path,exists=True,matching_entry_names=matches))
 except FileNotFoundError:emit('backup_location_check',dict(path=path,exists=False))
 except PermissionError:emit('backup_location_check',dict(path=path,permission_denied=True))
for args in [['systemctl','list-timers','--all','--no-pager'],['crontab','-l']]:
 p=subprocess.run(args,capture_output=True,text=True);emit('backup_schedule_check',dict(command=args,exit=p.returncode,lines=[l for l in (p.stdout+'\n'+p.stderr).splitlines() if any(w in l.lower() for w in ('mongo','moneda','backup','crontab','dump','snapshot'))]))
'''

if __name__=='__main__':
 capture('storage-corrected',SCRIPT)
 capture('volumes-and-host-backups',HOST,command='python3 -B -')
