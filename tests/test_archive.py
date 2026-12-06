import base64

from tests.support import BroadcastCase, REVISED, emit_scenario


class ArchiveTests(BroadcastCase):
    def test_n7_play_order_source_revision_and_reinitialize(self):
        self.amend(windows=[[0, 4], [9, 11]])
        old_audio = self.call('GET', '/asset', asset_id='D')
        e = self.permit('E', [8, 9])
        d = self.permit('D', [4, 8])
        self.assertLess(e, d)
        for permit in (e, d):
            self.air(permit, 202)
        self.advance(12)
        edition = self.call('POST', '/close')
        edition_id = edition['edition_id']
        first = self.call('GET', '/archive', edition_id=edition_id)
        actual = [[item['asset_id'], item['actual_start'], item['actual_end'], item['asset_revision']]
                  for item in edition['entries']]
        expected = [['D', 4, 8, 'r1'], ['E', 8, 9, 'r1']]
        self.assertEqual(expected, actual)
        self.assertEqual(old_audio, first['entries'][0]['source'])
        modified = bytearray(base64.b64decode(old_audio['audio_base64']))
        modified[-1] ^= 1
        revised = self.call('POST', '/asset', 201, asset_id='D', revision='r2', kind='description', beats=4,
                            audio_base64=base64.b64encode(modified).decode('ascii'))
        self.assertNotEqual(old_audio['sha256'], revised['sha256'])
        self.assertEqual({'error': 'asset_revision_mismatch'}, self.call(
            'POST', '/asset', 409, asset_id='D', revision='r1', kind='description', beats=4,
            audio_base64=revised['audio_base64']))
        self.reopen()
        reopened = self.call('GET', '/archive', edition_id=edition_id)
        self.assertEqual(first, reopened)
        self.assertEqual(revised, self.call('GET', '/asset', asset_id='D'))
        self.assertEqual('r2', self.preview('D')['asset_revision'])
        self.assertEqual(old_audio, self.call('GET', '/asset', asset_id='D', revision='r1'))
        self.assertEqual([[0, 4], [9, 11]], self.formal()['windows'])
        self.assertEqual(12, self.call('GET', '/performance')['beat'])
        self.assertEqual(edition, self.call('POST', '/close'))
        self.assertEqual(first['entries'][0]['start_id'], self.air(d)['receipt']['start_id'])
        actual_source = [reopened['edition_id'], reopened['entries'][0]['source']['sha256']]
        expected_source = [edition_id, old_audio['sha256']]
        self.assertEqual(expected_source, actual_source)
        emit_scenario('n7', {'signed_in_order': ['E', 'D'], 'clock_target': 12, 'new_asset_revision': 'r2'},
                      expected, actual, expected_source, actual_source,
                      ['play/receipts.py', 'archive/manifest.py', 'archive/editions.py', 'archive/lookup.py'],
                      '直接按应播拍位核对 D、E 顺序，并用换版前读取的素材摘要核对重开后的原件')

    def test_n7_unknown_edition(self):
        self.assertEqual({'error': 'edition_not_found'}, self.call('GET', '/archive', 404, edition_id=99))

    def test_n8_early_close_and_retry_after_completion(self):
        d = self.permit('D', [4, 8])
        self.air(d, 202)
        self.advance(7)
        self.assertEqual({'error': 'playout_active'}, self.call('POST', '/close', 409))
        self.assertEqual('started', self.status(d)['state'])
        self.assertEqual({'error': 'edition_not_found'}, self.call('GET', '/archive', 404, edition_id=1))
        self.advance(8)
        edition = self.call('POST', '/close')
        self.assertEqual(['D'], self.archived_assets(edition))
        self.assertEqual(8, edition['entries'][0]['actual_end'])
        self.assertEqual({'error': 'show_closed'}, self.call('POST', '/advance', 409, beat=9))
        self.assertEqual('show_closed', self.amend(409, windows=REVISED)['reason'])
        self.assertEqual(edition, self.call('POST', '/close'))
