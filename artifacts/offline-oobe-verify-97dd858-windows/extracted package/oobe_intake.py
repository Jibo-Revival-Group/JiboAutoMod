#!/usr/bin/env python3
"""Observe pre-provisioning credentials and optional service paths in a pinned offline backup."""
import argparse
from datetime import datetime, timezone
import html
import importlib.util
import json
from pathlib import Path
import re
import struct
import time

spec=importlib.util.spec_from_file_location('storage_evidence',Path(__file__).with_name('storage_evidence.py'))
S=importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
F=S.F; B=S.B; P=S.P
H=S.sibling('gpt_recovery')
FIELDS=('accessKeyId','secretAccessKey','region')
PATH='/jibo/credentials.json'
SERVICE_FILES=('jibo-jetstream-service.json','jibo-server-service.json')


def require(value):
    if not value: raise ValueError('oobe_intake_refused')


def classify(raw):
    if raw==b'':
        return dict(kind='empty-file',fields={name:'unobserved' for name in FIELDS},region=None,
                    regionSyntax='unobserved',unknownFieldsPresent=False,workflowHint='unprovisioned-evidence-review')
    value=S.parse(raw)
    fields={}
    for name in FIELDS:
        if name not in value: status='absent'
        elif value[name] is None: status='null'
        elif type(value[name]) is not str: status='unsupported-type'
        elif value[name]=='': status='blank'
        else: status='present'
        fields[name]=status
    region=value.get('region')
    valid=type(region) is str and bool(re.fullmatch('[a-z][a-z0-9-]{0,31}',region))
    region_syntax='supported' if valid else ('unobserved' if fields['region'] in ('absent','blank') else 'unsupported')
    if all(state in ('absent','blank') for state in fields.values()):
        kind='identity-fields-absent-or-blank'; hint='unprovisioned-evidence-review'
    elif all(state=='present' for state in fields.values()) and valid:
        kind='identity-fields-present'; hint='credentialed-evidence-review'
    else:
        kind='partial-or-unsupported-fields'; hint='partial-provisioning-review'
    return dict(kind=kind,fields=fields,region=region if valid else None,regionSyntax=region_syntax,
                unknownFieldsPresent=bool(set(value)-set(FIELDS)),workflowHint=hint)


class IntakeReader(F.PreviewReader):
    def check_ranges(self,ranges):
        require(all(0<=a<b<=self.blocks_count*self.block_size for a,b in self.metadata))
        ordered=sorted(ranges)
        require(all(a[1]<=b[0] for a,b in zip(ordered,ordered[1:])))
        require(all(end<=mstart or start>=mend for start,end in ranges for mstart,mend in self.metadata))

    def credentials(self):
        current=self.inode(2); seen={2}; ranges=[]; directories=[]
        for part,location in [('jibo','/'),('credentials.json','/jibo')]:
            require(current.mode&0xf000==0x4000 and current.size%self.block_size==0)
            spans=self.extent_ranges(current); ranges.extend(spans)
            matches=[]
            for name,number in self.directory_entries(current):
                if name==part:
                    require(not matches); matches.append(number)
            raw=b''.join(self._read_at(a,b-a) for a,b in spans)
            require(len(raw)==current.size)
            directories.append(dict(path=location,inode=current.number,sizeBytes=len(raw),sha256=F.sha(raw),
                                    fullyScanned=True,ranges=[dict(partitionByteOffset=a,sizeBytes=b-a) for a,b in spans]))
            if not matches:
                self.check_ranges(ranges)
                return ('parent-absent' if part=='jibo' else 'leaf-absent'),None,[],directories
            number=matches[0]; require(number not in seen and 1<=number<=self.inode_count); seen.add(number)
            if part=='jibo':
                current=self.inode(number)
                continue
            # Only this fixed leaf admits a valid zero-byte extent inode. All
            # nonempty files/directories keep the existing narrow profile.
            leaf=F.E.Ext4PathReader.inode(self,number)
            require(leaf.mode&0xf000==0x8000 and leaf.flags==F.E.EXT4_EXTENTS_FL and leaf.size<=P.LIMIT)
            if leaf.size==0:
                magic,entries,maximum,depth=struct.unpack_from('<HHHH',leaf.block_tree)
                require((magic,entries,maximum,depth)==(0xf30a,0,4,0) and leaf.block_tree[12:]==b'\0'*48)
                file_ranges=[]
            else: file_ranges=self.extent_ranges(leaf)
            self.check_ranges(ranges+file_ranges)
            return 'file-present',leaf,file_ranges,directories
        raise ValueError('oobe_intake_refused')

    def service_files(self):
        root=self.inode(2)
        require(root.mode&0xf000==0x4000 and root.size%self.block_size==0)
        root_spans=self.extent_ranges(root)
        etc=[number for name,number in self.directory_entries(root) if name=='etc']
        require(len(etc)<=1)
        if not etc:
            self.check_ranges(root_spans)
            return {name:'parent-absent' for name in SERVICE_FILES}
        require(1<=etc[0]<=self.inode_count and etc[0]!=root.number)
        directory=self.inode(etc[0])
        require(directory.mode&0xf000==0x4000 and directory.size%self.block_size==0)
        directory_spans=root_spans+self.extent_ranges(directory)
        entries={}
        for name,number in self.directory_entries(directory):
            if name in SERVICE_FILES:
                require(name not in entries)
                entries[name]=number
        results={}
        for name in SERVICE_FILES:
            status='leaf-absent'
            if name in entries:
                number=entries[name]
                require(1<=number<=self.inode_count and number not in (root.number,directory.number))
                leaf=F.E.Ext4PathReader.inode(self,number)
                status='regular-file-present' if leaf.mode&0xf000==0x8000 else 'unsupported-type'
            results[name]=status
        self.check_ranges(directory_spans)
        return results


def validate(value):
    fields=('schema','diskSectors','fullStorage','gptPrefix','credentialsPartition')
    schema=value.get('schema')
    require(schema in ('openjibo.oobe-intake-input.v1','openjibo.oobe-intake-input.v2','openjibo.oobe-intake-input.v3'))
    if schema=='openjibo.oobe-intake-input.v3':
        fields+=('servicesPartition',)
    P.exact(value,fields,'intake_manifest_fields')
    require(type(value['diskSectors']) is int and 68<=value['diskSectors']<=S.MAX_STORAGE//512)
    for name,limit in [('fullStorage',S.MAX_STORAGE),('gptPrefix',F.G.MAX_PREFIX_BYTES)]:
        item=value[name]; P.exact(item,('sha256','sizeBytes'),'intake_pin_fields')
        require(type(item['sha256']) is str and P.HASH.fullmatch(item['sha256']))
        require(type(item['sizeBytes']) is int and 0<item['sizeBytes']<=limit and item['sizeBytes']%512==0)
    boundary=value['diskSectors']*512
    retained_size=value['fullStorage']['sizeBytes']
    if value['schema']=='openjibo.oobe-intake-input.v1':
        require(retained_size==boundary)
    else:
        require(retained_size>=boundary)
    require(1024<=value['gptPrefix']['sizeBytes']<=boundary)
    require(type(value['credentialsPartition']) is str and re.fullmatch('[A-Za-z0-9_.-]{1,36}',value['credentialsPartition']))
    if 'servicesPartition' in value:
        require(type(value['servicesPartition']) is str and re.fullmatch('[A-Za-z0-9_.-]{1,36}',value['servicesPartition']))
        require(value['servicesPartition']!=value['credentialsPartition'])


def partition_reader(layout,name,read_at):
    matches=[part for part in layout['partitions'] if part['name']==name]
    require(len(matches)==1)
    partition=matches[0]
    start=partition['start_sector']*512; length=partition['size_sectors']*512
    require(2048<=length<=F.MAX_IMAGE)
    def partition_read(offset,count):
        require(type(offset) is int and type(count) is int and 0<=offset and 0<count and offset+count<=length)
        return read_at(start+offset,count)
    return partition,IntakeReader(partition_read,length)


def inspect(manifest_path,manifest_pin,inputs,output,synthetic_demo=False,*,full_storage=None):
    require(type(synthetic_demo) is bool)
    value,_=S.E.read_json(manifest_path,manifest_pin); validate(value)
    require((inputs is None)!=(full_storage is None))
    if inputs is not None:
        inputs=B.A.R.ordinary_path(inputs); require(inputs.is_dir())
        full_storage=inputs/'full-storage.bin'
    output=Path(output).absolute(); B.A.R.ordinary_path(output.parent); require(not output.exists())
    recovery=None; services=None
    boundary=value['diskSectors']*512
    with F.retained_image(full_storage,value['fullStorage'],time.monotonic()+600) as read_at:
        size=value['gptPrefix']['sizeBytes']
        prefix=b''.join(read_at(a,min(1048576,size-a)) for a in range(0,size,1048576))
        require(F.sha(prefix)==value['gptPrefix']['sha256'])
        layout=F.G.audit_primary_gpt(prefix,value['diskSectors'])
        if value['schema']!='openjibo.oobe-intake-input.v1':
            capture_sectors=value['fullStorage']['sizeBytes']//512
            recorded_sectors=value['diskSectors']
            recovery=(H.audit_reader(read_at,recorded_sectors) if capture_sectors==recorded_sectors else
                      H.audit_recorded_boundary(read_at,capture_sectors,recorded_sectors))
        if 'servicesPartition' in value:
            services_partition,services_reader=partition_reader(layout,value['servicesPartition'],read_at)
            services=dict(partition=services_partition,
                          pathStates={'/etc/'+name:status for name,status in services_reader.service_files().items()},
                          fileContentsRead=False,runtimeServiceSelectionVerified=False)
        partition,reader=partition_reader(layout,value['credentialsPartition'],read_at)
        start=partition['start_sector']*512
        status,inode,spans,directories=reader.credentials()
        raw=None if inode is None else (b'' if inode.size==0 else reader.read_file(inode,P.LIMIT))
        observation=(classify(raw) if raw is not None else
                     dict(kind=status,fields={name:'unobserved' for name in FIELDS},region=None,regionSyntax='unobserved',
                          unknownFieldsPresent=False,workflowHint='unprovisioned-evidence-review' if status=='leaf-absent' else 'path-review-required'))
        file=dict(path=PATH,pathStatus=status,inode=inode.number if inode else None,sizeBytes=len(raw) if raw is not None else None,
                  sha256=F.sha(raw) if raw is not None else None,
                  ranges=[dict(partitionByteOffset=a,fullStorageByteOffset=start+a,sizeBytes=b-a) for a,b in spans])
    result=dict(schema='openjibo.oobe-storage-intake.v1',checkedAtUtc=datetime.now(timezone.utc).isoformat(),syntheticDemo=synthetic_demo,
                manifestSha256=manifest_pin,manifestCanonicalSha256=P.digest(value),fullStorage=value['fullStorage'],gptPrefix=value['gptPrefix'],
                partition=partition,file=file,directoryEvidence=directories,credentialObservation=observation,intakeComplete=True,
                partitionSelection='operator-supplied-exact-gpt-name',runtimeMountMappingVerified=False,installedReleaseVerified=False,
                physicalDeviceAssociationVerified=False,factoryStateVerified=False,oobeStateVerified=False,credentialValidityVerified=False,
                rawCredentialFileExported=False,credentialSecretValuesExported=False,credentialsCreated=False,regionInferred=False,filesystemIntegrityVerified=False,
                blockOwnershipVerified=False,recoveryAssociationVerified=False,conversionPlanProduced=False,executionSupported=False,
                readyForApply=False,deviceWritesPerformed=False,networkRequestsPerformed=False,
                inputTrust='operator-pinned-not-provenance-or-device-authenticated',
                requiredBeforeProvisioning=['device-specific-release-mount-and-recovery-association','review-unprovisioned-or-partial-intake',
                                            'owner-and-device-enrollment-contract','verified-target-and-native-routing',
                                            'bounded-confirmed-write-readback-and-rollback'],
                codeSha256=dict(intake=F.sha(Path(__file__).read_bytes()),storage=F.sha(Path(S.__file__).read_bytes()),
                                filesystemProfile=F.sha(Path(F.__file__).read_bytes()),ext4Parser=F.sha(Path(F.E.__file__).read_bytes()),
                                gptParser=F.sha(Path(F.G.__file__).read_bytes())))
    geometry_page=''
    if recovery is not None:
        trailing=value['fullStorage']['sizeBytes']-boundary
        result.update(schema='openjibo.oobe-storage-intake.v2',gptRecovery=recovery,
                      recordedBoundaryBytes=boundary,trailingBackupBytes=trailing)
        geometry_page=('<p>Both GPT copies and the protective MBR verified at the recorded boundary. '
                       'Trailing backup bytes included in the full hash: '+str(trailing)+'.</p>')
    escape=lambda v:html.escape(str(v),quote=True)
    services_page=''
    if services is not None:
        result.update(schema='openjibo.oobe-storage-intake.v3',serviceConfigurationObservation=services)
        service_rows=''.join('<li>'+escape(path)+': '+escape(state)+'</li>'
                             for path,state in services['pathStates'].items())
        services_page=('<h2>Service configuration paths</h2><p>Selected partition: '+
                       escape(services['partition']['name'])+'</p><ul>'+service_rows+
                       '</ul><p>File contents and active runtime routing are unverified.</p>')
    rows=''.join('<tr><td>'+name+'</td><td>'+escape(state)+'</td></tr>' for name,state in observation['fields'].items())
    page=('<!doctype html><html lang="en"><meta charset="utf-8"><title>OOBE credential intake</title>'
          '<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
          '<style>body{font:16px system-ui;max-width:850px;margin:40px auto;padding:20px}td{padding:10px;border-bottom:1px solid #ddd}</style>'
          '<h1>OOBE credential intake</h1><p>'+('Synthetic demo · ' if synthetic_demo else '')+'Observation complete · Device/OOBE state unverified · Apply unavailable</p>'
          +geometry_page+
          '<p>Selected partition: '+escape(partition['name'])+'<br>Partition-root path: '+PATH+'<br>Path: '+escape(status)+
          '<br>Observation: '+escape(observation['kind'])+'<br>Workflow hint: '+escape(observation['workflowHint'])+'</p>'
          '<table><tr><th>Field</th><th>Observed state</th></tr>'+rows+'</table><p>Region: '+escape(observation['region'] or 'Not established')+'</p>'
          +services_page+
          '<p>Absent or blank fields do not prove factory condition, ownership, OOBE mode, valid recovery, or deployment readiness. No credential or region is created.</p>'
          '<p>Keep device-specific recovery and identity associations separate. Unsupported/corrupt filesystems are refused rather than reported as absent.</p>'
          '<a href="intake.json">Report and file hashes</a></html>').encode('utf-8')
    output=B.new_directory(output); B.write(output/'intake.html',page)
    result['files']=[dict(file='intake.html',sizeBytes=len(page),sha256=F.sha(page))]
    B.write(output/'intake.json',P.canonical(result)+b'\n')
    return result


def verify_intake(output, intake_pin):
    """Verify the exported report and page against a separately retained hash."""
    require(type(intake_pin) is str and P.HASH.fullmatch(intake_pin))
    output = B.A.R.ordinary_path(output)
    require(output.is_dir())
    expected = {'intake.json', 'intake.html'}
    for child in output.iterdir():
        require(child.name in expected)
        expected.remove(child.name)
    require(not expected)

    result = S.parse(B.read(output/'intake.json', P.LIMIT))
    require(P.digest(result) == intake_pin)
    require(result['schema'] in ('openjibo.oobe-storage-intake.v1', 'openjibo.oobe-storage-intake.v2',
                                 'openjibo.oobe-storage-intake.v3'))
    require(result['intakeComplete'] is True)
    require(all(result[name] is False for name in
                ('rawCredentialFileExported', 'credentialSecretValuesExported', 'credentialsCreated',
                 'executionSupported', 'readyForApply', 'deviceWritesPerformed', 'networkRequestsPerformed')))
    files = result['files']
    require(type(files) is list and len(files) == 1)
    entry = files[0]
    P.exact(entry, ('file', 'sizeBytes', 'sha256'), 'intake_file_entry')
    require(entry['file'] == 'intake.html' and type(entry['sizeBytes']) is int and
            0 < entry['sizeBytes'] <= P.LIMIT)
    page = B.read(output/'intake.html', entry['sizeBytes'])
    require(len(page) == entry['sizeBytes'] and F.sha(page) == entry['sha256'])
    return dict(intakeVerified=True, intakeSha256=intake_pin, verifiedFileCount=1, readyForApply=False)


def main():
    class Parser(argparse.ArgumentParser):
        def error(self,message): self.exit(2,'OOBE intake refused; see Docs/oobe-storage-intake.md.\n')
    parser=Parser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--manifest',type=Path)
    mode.add_argument('--verify-intake',type=Path,help='Verify a completed local intake directory')
    parser.add_argument('--output',type=Path)
    source=parser.add_mutually_exclusive_group()
    source.add_argument('--inputs',type=Path,help='Private directory containing full-storage.bin')
    source.add_argument('--full-storage',type=Path,help='Original retained backup file')
    parser.add_argument('--manifest-sha256')
    parser.add_argument('--intake-sha256',help='Canonical hash retained from the original successful intake')
    args=parser.parse_args()
    errors=(ValueError,OSError,UnicodeError,KeyError,TypeError,B.A.CaptureFailure,F.E.Ext4PathError,RecursionError)
    if args.verify_intake is not None:
        if args.intake_sha256 is None or any(value is not None for value in
                                             (args.inputs,args.full_storage,args.output,args.manifest_sha256)):
            parser.error('Verification requires --intake-sha256 and no inspection arguments.')
        try: result=verify_intake(args.verify_intake,args.intake_sha256)
        except errors:
            parser.exit(2,'OOBE intake verification refused; check the retained hash and complete report files.\n')
        print(json.dumps(result,sort_keys=True))
        return
    if (args.intake_sha256 is not None or args.output is None or args.manifest_sha256 is None or
            (args.inputs is None and args.full_storage is None)):
        parser.error('Inspection requires --manifest-sha256, --output and one backup input.')
    try: result=inspect(args.manifest,args.manifest_sha256,args.inputs,args.output,full_storage=args.full_storage)
    except errors:
        parser.exit(2,'OOBE intake refused; check pinned storage, explicit partition, supported profile and new output.\n')
    print(json.dumps(dict(intakeComplete=True,intakeSha256=P.digest(result),readyForApply=False),sort_keys=True))


if __name__=='__main__': main()
