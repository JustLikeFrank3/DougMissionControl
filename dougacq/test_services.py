import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import receive
import recover
import research


class TestServices(unittest.TestCase):
    def test_watch_and_offers(self):
        html = '<script type="application/ld+json">' + json.dumps({
            '@type':'Product','mpn':'A','offers':{'price':'12.00','priceCurrency':'USD',
                                                  'availability':'https://schema.org/InStock'}}) + '</script>'
        with tempfile.TemporaryDirectory() as d, patch.object(research,'DB',Path(d)/'test.db'), \
                patch.object(research,'page',return_value=('https://example.org',html)), \
                patch.object(research,'public_address'):
            research.run('watch',dict(url='https://example.org',below=13,currency='USD'))
            research.refresh()
            self.assertIn('matched',research.run('watches',{}))
            self.assertIn('12.00',research.run('prices',dict(url='https://example.org')))
            self.assertNotIn('matched',research.run('watch',dict(url='https://example.org',currency='EUR',below=20)))
            research.refresh()
            self.assertIn('unknown',research.run('watches',{}))

    def test_local_addresses(self):
        for address in ('http://localhost/', 'http://127.0.0.1/', 'http://10.77.0.1/',
                        'http://100.64.196.84/', 'http://169.254.169.254/'):
            with self.assertRaises(PermissionError):
                research.public_address(address)

    def test_map(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'map'
            path.write_text('0x0 0x4 ?\n0x4 0x3 +\n0x7 0x1 -\n')
            self.assertFalse(recover.complete(path,4,4))
            path.write_text('0x0 0x4 ?\n0x4 0x4 +\n')
            self.assertTrue(recover.complete(path,4,4))
            self.assertFalse(recover.complete(path,4,5))

    def test_usb_guard(self):
        with patch.object(Path,'resolve',return_value=Path('/dev/sdz')), patch('subprocess.check_output') as ls:
            for tran,mount in [('sata',None),('usb','/media/usb'),('usb','[SWAP]')]:
                ls.return_value=json.dumps({'blockdevices':[dict(type='disk',tran=tran,serial='a',size=123,
                      mountpoints=[None],children=[dict(type='part',mountpoints=[mount])])]})
                with self.assertRaises(ValueError):
                    recover.source('usb-test')
            with self.assertRaises(ValueError):
                recover.source('usb-test-part1')

    def test_isolated_retro(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, RETRO_DIR=d+'/lab',
                RETRO_RESERVE_GB='0',RETRO_LSBLK=d+'/none'), patch.multiple(receive,
                ROOT=Path(d),PART=Path(d)/'stage',STATE=Path(d)/'state'):
            path = Path(__file__).resolve().parents[1]/'douglas/douglas-retro.py'
            spec = importlib.util.spec_from_file_location('retro',path)
            retro = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(retro)
            retro.log = lambda msg: None
            lab = retro.Lab()
            self.assertEqual(Path(lab.root),Path(d)/'lab')
            threading.Thread(target=lab.work,daemon=True).start()
            def call(op,**kwargs):
                reply=lab.call(dict(op=op,**kwargs),True)
                if not reply['ok']:
                    raise ValueError(reply['text'])
                return reply
            job = 'a'*32
            def send(op,**kwargs):
                return receive.request(dict(id=job,op=op,**kwargs))
            with patch.object(receive,'retro',call):
                data = os.urandom(receive.BLOCK+131)
                send('begin',size=len(data),extent=receive.BLOCK,label='Test')
                for i in (1,0):
                    part=data[i*receive.BLOCK:(i+1)*receive.BLOCK]
                    send('piece',index=i,offset=0,data=base64.b64encode(part))
                    with self.assertRaises(ValueError):
                        send('seal',index=i,digest='incorrect')
                    send('seal',index=i,digest=hashlib.sha256(part).hexdigest())
                    if i==1:
                        with self.assertRaises(ValueError):
                            send('finish')
                send('finish')
                with receive.LOCK:
                    result=send('status')
                self.assertEqual(result['state'],'archived')
                self.assertEqual(result['sha256'],hashlib.sha256(data).hexdigest())
                self.assertEqual(len(call('images')['images']),1)


if __name__ == '__main__':
    unittest.main()
