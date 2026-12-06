from tests.support import BroadcastCase, emit_scenario


class PreflightTests(BroadcastCase):
    def test_n1_exact_fit_and_signed_original(self):
        table = [[0, 4], [6, 12]]
        self.amend(windows=table)
        proof = self.preview('C')
        self.assertEqual([[4, 6]], proof['candidates'])
        self.assertEqual(proof, self.call('GET', '/preview', preview_id=proof['preview_id']))
        permit = self.call('POST', '/issue', 201, preview_id=proof['preview_id'], window=[4, 6])
        original = self.call('GET', '/permit', permit_id=permit['permit_id'])
        self.assertEqual(permit, original)
        actual = [original['window'], original['asset_id'], original['asset_revision']]
        expected = [[4, 6], 'C', 'r1']
        self.assertEqual(expected, actual)
        emit_scenario('n1', {'protection': table, 'total_beats': 12, 'asset_beats': 2}, [[4, 6]],
                      proof['candidates'], expected, actual,
                      ['proof/windows.py', 'proof/placement.py', 'proof/previews.py', 'issue/permits.py'],
                      '手算 [0,12) 中仅 [4,6) 可用，长度恰为两拍，正式单应保留这段和 C/r1')

    def test_n1_nested_windows(self):
        table = [[0, 4], [1, 2], [6, 12], [6, 6]]
        self.assertEqual([[0, 4], [6, 12]], self.amend(windows=table)['windows'])
        proof = self.preview('C', windows=table)
        self.assertEqual([[4, 6]], proof['candidates'])
        permit = self.call('POST', '/issue', 201, preview_id=proof['preview_id'], window=[4, 6])
        self.assertEqual([4, 6], permit['window'])

    def test_n1_empty_candidates(self):
        self.amend(windows=[[0, 12]])
        proof = self.preview('C')
        self.assertEqual([], proof['candidates'])
        self.assertEqual(proof, self.call('GET', '/preview', preview_id=proof['preview_id']))
        denial = self.call('POST', '/issue', 400, preview_id=proof['preview_id'], window=[4, 6])
        self.assertEqual('invalid_candidate', denial['error'])
        self.assertNotIn('permit_id', denial)

    def test_n1_foreign_candidate(self):
        proof = self.preview('D')
        self.assertEqual([[4, 8], [5, 9]], proof['candidates'])
        denial = self.call('POST', '/issue', 400, preview_id=proof['preview_id'], window=[3, 7])
        self.assertEqual({'error': 'invalid_candidate'}, denial)
        self.assertEqual([[0, 4], [9, 12]], self.formal()['windows'])
        self.assertEqual([[0, 4], [9, 12]], self.preview('C')['protection'])
        self.assertEqual([[0, 4], [8, 12]], self.preview('C', windows=[[0, 1], [1, 4], [8, 12]])['protection'])
        self.assertEqual([[0, 4], [1, 5], [2, 6], [3, 7], [4, 8], [5, 9], [6, 10], [7, 11], [8, 12]],
                         self.preview('D', windows=[])['candidates'])

    def test_n2_reversed_interval(self):
        denial = self.call('POST', '/preview', 400, asset_id='C', windows=[[6, 4]])
        self.assertEqual({'error': 'invalid_window'}, denial)
        self.assertEqual([[4, 6], [5, 7], [6, 8], [7, 9]], self.preview('C')['candidates'])

    def test_n2_invalid_inputs(self):
        for payload in ({}, {'asset_id': 'C', 'windows': None}, {'asset_id': 'C', 'windows': [[0]]},
                        {'asset_id': 'C', 'windows': [[0, 13]]}, {'asset_id': 'C', 'windows': [[-1, 4]]},
                        {'asset_id': 'C', 'windows': [[0, True]]}, {'asset_id': 'opening'}):
            with self.subTest(payload=payload):
                failure = self.call('POST', '/preview', 400, **payload)
                self.assertIn('error', failure)
                self.assertNotIn('preview_id', failure)
        for payload in ({'asset_id': 'missing'}, {'asset_id': 'C', 'asset_revision': 'missing'}):
            self.assertEqual({'error': 'asset_not_found'}, self.call('POST', '/preview', 404, **payload))
        unchanged = self.call('GET', '/asset', asset_id='C')
        invalid_asset = {'asset_id': 'C', 'revision': 'broken', 'beats': 0, 'kind': 'description',
                         'audio_base64': unchanged['audio_base64']}
        self.assertEqual({'error': 'invalid_integer'}, self.call('POST', '/asset', 400, **invalid_asset))
        self.assertEqual(unchanged, self.call('GET', '/asset', asset_id='C'))

    def test_n3_stale_preview_but_existing_permit_survives(self):
        proof = self.preview('D')
        permit = self.permit('D', [4, 8])
        self.amend()
        response = self.call('POST', '/issue', 409, preview_id=proof['preview_id'], window=[4, 8])
        self.assertEqual({'error': 'stale_preview'}, response)
        self.assertEqual(proof, self.call('GET', '/preview', preview_id=proof['preview_id']))
        self.assertEqual([4, 8], self.call('GET', '/permit', permit_id=permit)['window'])
        self.assertEqual([], self.preview('D')['candidates'])
