"""Install the current local Courtside backend as a macOS login LaunchAgent."""
from pathlib import Path
import argparse,os,plistlib,subprocess,sys
ROOT=Path(__file__).resolve().parent
LABEL='com.courtside.nba-research'


def install():
    if sys.platform!='darwin':raise RuntimeError('This login service installer requires macOS')
    destination=Path.home()/'Library/LaunchAgents'/f'{LABEL}.plist'
    value={'Label':LABEL,'ProgramArguments':[str(ROOT/'.venv/bin/python'),'-u',str(ROOT/'server.py'),'--port','8766'],
        'WorkingDirectory':str(ROOT),'RunAtLoad':True,'KeepAlive':True,'ThrottleInterval':30,'ExitTimeOut':45,
        'EnvironmentVariables':{'PATH':'/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin','PYTHONUNBUFFERED':'1'},
        'StandardOutPath':str(ROOT/'.cache/backend-service.log'),'StandardErrorPath':str(ROOT/'.cache/backend-service-error.log')}
    if destination.exists():
        previous=plistlib.loads(destination.read_bytes())
        if previous.get('ProgramArguments')!=value['ProgramArguments']:raise RuntimeError('Existing service belongs to a different checkout; inspect it before replacing')
    destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(plistlib.dumps(value))
    domain=f'gui/{os.getuid()}';loaded=subprocess.run(['launchctl','print',domain+'/'+LABEL],capture_output=True).returncode==0
    if loaded:subprocess.run(['launchctl','bootout',domain+'/'+LABEL],check=True)
    subprocess.run(['launchctl','bootstrap',domain,str(destination)],check=True)
    return {'label':LABEL,'plist':str(destination),'domain':domain,'startsAtLogin':True,'restartOnExit':True,'requiresAwakeLoggedInHost':True}

if __name__=='__main__':
    import json
    print(json.dumps(install()))
