import datetime, hashlib, json, pathlib, subprocess, sys
sys.stdout.reconfigure(encoding='utf-8')

OUT = pathlib.Path(__file__).parent
SSH = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'StrictHostKeyChecking=yes', '-i', str(pathlib.Path.home()/'.ssh/id_ed25519_hostinger_vps'), 'athul@187.127.175.69']

def collect(name, command):
    if (OUT/(name+'.json')).exists():
        return json.loads((OUT/(name+'.json')).read_text(encoding='utf-8'))
    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    p = subprocess.run(SSH+['bash -s'], input=(command+'\n').encode(), capture_output=True, timeout=50)
    result = dict(started_utc=started, ended_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), command=command, exit_code=p.returncode, stdout=p.stdout.decode(errors='replace'), stderr=p.stderr.decode(errors='replace'))
    (OUT/(name+'.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result

if __name__ == '__main__':
    r=collect('docker', '''date -u --iso-8601=ns
docker ps -a --no-trunc
docker ps -aq | xargs -r docker inspect --format '{{.Name}} created={{.Created}} started={{.State.StartedAt}} status={{.State.Status}} privileged={{.HostConfig.Privileged}} pid={{.HostConfig.PidMode}} apparmor={{.AppArmorProfile}} security={{json .HostConfig.SecurityOpt}} mounts={{json .Mounts}}'
docker images --no-trunc --format '{{.ID}} {{.Repository}}:{{.Tag}} {{.CreatedAt}}'
docker network ls -q | xargs -r docker network inspect --format '{{.Name}} {{.Created}} {{json .IPAM.Config}}'
docker volume ls -q | xargs -r docker volume inspect --format '{{.Name}} {{.CreatedAt}} {{.Driver}}'
docker info --format '{{json .SecurityOptions}}'
docker events --since '2026-11-27T11:45:00Z' --until '2026-11-27T12:19:00Z' --format '{{.TimeNano}} {{.Type}} {{.Action}} {{.Actor.ID}} {{index .Actor.Attributes "name"}}'
''')
    print('DOCKER SECURITY', '\n'.join(x for x in r['stdout'].splitlines() if 'privileged=' in x))
    ev=[x for x in r['stdout'].splitlines() if len(x.split(' ')[0])==19 and x.split(' ')[0].isdigit()]
    print('EVENT RANGE',ev[:1],ev[-1:], 'count',len(ev))
    r=collect('access-persistence', '''date -u --iso-8601=ns
id
getent group docker sudo adm systemd-journal
getent passwd | awk -F: '$3==0 || ($3>=1000 && $3<65534) {print $1 ":" $3 ":" $4 ":" $6 ":" $7}'
ls -ld /root /root/.ssh /root/.ssh/authorized_keys /home/*/.ssh /home/*/.ssh/authorized_keys /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*
stat /home/athul/.ssh/authorized_keys
ssh-keygen -lf /home/athul/.ssh/authorized_keys
crontab -l
cat /etc/crontab
find /etc/cron.d /etc/cron.daily /etc/cron.hourly /etc/cron.weekly /etc/cron.monthly /etc/systemd/system /etc/ssh /etc/sudoers.d -maxdepth 3 -type f -printf '%TY-%Tm-%TdT%TH:%TM:%TS %u:%g %m %p\\n'
systemctl list-timers --all --no-pager
systemctl list-units --type=service --state=running --no-pager
systemctl --user list-unit-files --no-pager
journalctl -q --utc --since '2026-11-27 11:45:00' -u ssh -u sshd -u nginx -u docker -u apparmor --no-pager
journalctl -q -k --utc --since '2026-11-27 11:45:00' --grep='apparmor|DENIED|audit' --no-pager
cat /sys/module/apparmor/parameters/enabled
head -c 100 /var/log/auth.log /var/log/kern.log /var/log/nginx/error.log /sys/kernel/security/apparmor/profiles
command -v last lastb aa-status auditctl ausearch
loginctl list-sessions --no-pager
''')
    print('ACCESS',r['stdout'][:17000],r['stderr'])
    r=collect('nginx-health', '''date -u --iso-8601=ns
stat /etc/nginx/sites-available/calculator.monedatechnologies.com /etc/nginx/sites-available/calculator.monedatechnologies.com.before-ip-fix-20261127 /run/nginx.pid
sha256sum /etc/nginx/sites-available/calculator.monedatechnologies.com*
diff -u /etc/nginx/sites-available/calculator.monedatechnologies.com.before-ip-fix-20261127 /etc/nginx/sites-available/calculator.monedatechnologies.com
find /etc/nginx -maxdepth 3 -type f -printf '%TY-%Tm-%TdT%TH:%TM:%TS %u:%g %m %s %p\\n'
cat /etc/nginx/nginx.conf /etc/nginx/sites-available/calculator.monedatechnologies.com
ls -la /etc/nginx/sites-enabled /etc/nginx/conf.d
systemctl show nginx docker apparmor auditd -p Id -p ActiveState -p SubState -p MainPID -p ExecMainStartTimestamp
ps -eo user,pid,ppid,lstart,comm --sort=pid
ss -lntup
findmnt -rn -o TARGET,SOURCE,FSTYPE
ufw status
nft list ruleset
iptables -S
cd /opt/apps/moneda/calculator
git rev-parse HEAD
git status --short
stat .env docker/nginx.conf docker-compose.yml
sha256sum docker/nginx.conf docker-compose.yml
docker exec calculator-frontend-1 cat /etc/nginx/nginx.conf /etc/nginx/conf.d/default.conf
docker exec calculator-frontend-1 sha256sum /etc/nginx/conf.d/default.conf
docker logs --since '2026-11-27T11:45:00Z' --until '2026-11-27T12:19:00Z' --tail 30 calculator-frontend-1 2>&1 | grep -E 'entrypoint|notice|emerg|alert|error|warn'
for url in http://127.0.0.1:5005/health http://127.0.0.1:3005/ https://calculator.monedatechnologies.com/ https://calculator.monedatechnologies.com/api/v1/health; do printf '\\nURL %s\\n' "$url"; curl --max-time 10 -sS -o /dev/null -w 'http=%{http_code} remote=%{remote_ip} tls_verify=%{ssl_verify_result} seconds=%{time_total}\\n' "$url"; done
''')
    print('HEALTH',r['stdout'][-6500:],r['stderr'])
    source=pathlib.Path(r'C:\Users\athul\.codex\sessions\2026\11\11\rollout-2026-11-11T23-39-53-01a1cbcd-4ff6-7200-8842-791a03ab983e.jsonl')
    records=[]
    for n,line in enumerate(source.open(encoding='utf-8'),1):
        d=json.loads(line); it=d.get('payload',{}).get('item',{})
        if it.get('type')=='CommandExecution' and 'docker run --rm -i --network none --pid=host' in ' '.join(it.get('command',[])):
            records.append(dict(line=n,timestamp=d.get('timestamp'),command=it.get('command'),output=it.get('aggregated_output'),exit_code=it.get('exit_code'),started_at_ms=d['payload'].get('started_at_ms'),completed_at_ms=d['payload'].get('completed_at_ms')))
    (OUT/'previous-helper-commands.json').write_text(json.dumps(dict(source=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),records=records),indent=2),encoding='utf-8')
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file() and p.name!='SHA256.json'}
    (OUT/'SHA256.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('Evidence saved',OUT)
