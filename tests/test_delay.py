from tests.support import BroadcastCase


class DelayRegistrationTests(BroadcastCase):
    def enable(self, skip_beats=(5, 7), sync_beat=8):
        permit = self.permit('E', [4, 5])
        setting = self.call('POST', '/delay', permit_id=permit, sync_beat=sync_beat,
                            skip_beats=list(skip_beats))
        return permit, setting

    def test_d1_registration_validation(self):
        a = self.permit('E', [4, 5])
        d = self.permit('D', [4, 8])
        for payload in ({}, {'permit_id': a}, {'permit_id': a, 'sync_beat': 8},
                        {'permit_id': a, 'sync_beat': 8, 'skip_beats': []},
                        {'permit_id': a, 'sync_beat': 8, 'skip_beats': [5, 5]},
                        {'permit_id': a, 'sync_beat': 8, 'skip_beats': [4]},
                        {'permit_id': a, 'sync_beat': 8, 'skip_beats': [8]},
                        {'permit_id': a, 'sync_beat': 13, 'skip_beats': [5]},
                        {'permit_id': a, 'sync_beat': 4, 'skip_beats': [5]}):
            with self.subTest(payload=payload):
                failure = self.call('POST', '/delay', 400, **payload)
                self.assertIn('error', failure)
        self.assertEqual({'error': 'permit_not_found'},
                         self.call('POST', '/delay', 404, permit_id=99, sync_beat=8, skip_beats=[5]))
        # quiet beat inside protection, multi-beat insertion, insertion touching protection
        self.call('POST', '/delay', 409, permit_id=a, sync_beat=11, skip_beats=[10])
        self.call('POST', '/delay', 409, permit_id=d, sync_beat=10, skip_beats=[5])
        tail = self.permit('E', [8, 9])
        self.call('POST', '/delay', 409, permit_id=tail, sync_beat=11, skip_beats=[10])

    def test_d1_replay_and_mismatch(self):
        a, setting = self.enable()
        self.assertEqual({'show_id': self.show_id, 'permit_id': a, 'sync_beat': 8, 'skip_beats': [5, 7]},
                         setting)
        self.assertEqual(setting, self.call('POST', '/delay', permit_id=a, sync_beat=8, skip_beats=[7, 5]))
        self.call('POST', '/delay', 409, permit_id=a, sync_beat=8, skip_beats=[5, 6])
        self.call('POST', '/delay', 409, permit_id=a, sync_beat=9, skip_beats=[5, 7])
        self.reopen()
        self.assertEqual(setting, self.call('POST', '/delay', permit_id=a, sync_beat=8, skip_beats=[5, 7]))

    def test_d1_show_state_guards(self):
        a = self.permit('E', [4, 5])
        self.air(a, 202)
        self.call('POST', '/delay', 409, permit_id=a, sync_beat=8, skip_beats=[5])

    def test_d1_walked_show_cannot_enable(self):
        a = self.permit('E', [4, 5])
        self.advance(1)
        self.call('POST', '/delay', 409, permit_id=a, sync_beat=8, skip_beats=[5])

    def test_d1_pending_amendment_blocks_and_settled_allows(self):
        a = self.permit('E', [4, 5])
        self.link.mode = 'down'
        self.assertEqual('pending', self.amend(202)['state'])
        self.call('POST', '/delay', 409, permit_id=a, sync_beat=8, skip_beats=[5])
        self.reopen()
        self.assertEqual('confirmed', self.call('GET', '/amend', request_id='R')['state'])
        # the confirmed table [[0,4],[6,7],[9,12]] now applies: quiet beat 6 is protected
        self.call('POST', '/delay', 409, permit_id=a, sync_beat=8, skip_beats=[6])
        setting = self.call('POST', '/delay', permit_id=a, sync_beat=8, skip_beats=[5, 7])
        self.assertEqual([5, 7], setting['skip_beats'])
        # new amendments are locked, the settled one stays queryable and replayable
        self.call('POST', '/amend', 409, request_id='new', windows=[[0, 4], [9, 12]])
        self.assertEqual('confirmed', self.call('GET', '/amend', request_id='R')['state'])
        self.assertEqual('confirmed', self.amend()['state'])


class DelayPlayoutTests(BroadcastCase):
    def enable(self, sync_beat=8, skip_beats=(5, 7)):
        a = self.permit('E', [4, 5])
        self.call('POST', '/delay', permit_id=a, sync_beat=sync_beat, skip_beats=list(skip_beats))
        return a

    def test_d2_insertion_permit_queue_and_receipt(self):
        a = self.enable()
        queued = {'state': 'queued', 'permit_id': a, 'start': 4}
        self.assertEqual(queued, self.air(a, 202))
        self.advance(4)
        receipt = self.air(a)['receipt']
        self.assertEqual((4, 4, 5), (receipt['program_beat'], receipt['actual_start'], receipt['end']))
        self.assertEqual(receipt, self.status(a)['receipt'])
        self.advance(5)
        self.assertEqual(5, self.status(a)['completed_at'])

    def test_d2_ordinary_permit_on_insertion_program_beat(self):
        a = self.enable()
        b = self.permit('E', [4, 5])
        self.assertEqual({'state': 'queued', 'permit_id': b, 'start': 4}, self.air(b, 202))
        other = self.permit('E', [4, 5])
        self.air(other, 409)
        self.advance(6)
        receipt = self.status(b)['receipt']
        self.assertEqual((4, 5, 6), (receipt['program_beat'], receipt['actual_start'], receipt['end']))
        performance = self.call('GET', '/performance')
        row = next(row for row in performance['timeline'] if row['output_beat'] == 5)
        self.assertEqual({'output_beat': 5, 'program_beat': 4, 'kind': 'oral', 'permit_id': b}, row)
        self.assertEqual(6, performance['next_program_beat'])

    def test_d2_multi_beat_permit_rejected(self):
        self.enable()
        d = self.permit('D', [4, 8])
        self.assertEqual({'error': 'unplayable'}, self.air(d, 409))

    def test_d2_sync_at_end_boundary(self):
        self.enable(sync_beat=12, skip_beats=(5, 8))
        self.advance(12)
        performance = self.call('GET', '/performance')
        self.assertEqual(list(range(12)), [row['output_beat'] for row in performance['timeline']])
        self.assertEqual([8], performance['skipped'])
        self.assertEqual(12, performance['next_program_beat'])
        self.assertEqual(11, performance['timeline'][-1]['program_beat'])
        edition = self.call('POST', '/close')
        self.assertEqual([8], edition['skipped'])
        self.assertEqual(performance['timeline'], edition['timeline'])

    def test_d2_early_close_keeps_walking(self):
        a = self.enable()
        self.advance(2)
        self.call('POST', '/close', 409)
        self.assertFalse(self.call('GET', '/performance')['closed'])
        self.advance(12)
        edition = self.call('POST', '/close')
        self.assertEqual({'error': 'show_closed'}, self.call('POST', '/advance', 409, beat=12))
        self.assertEqual(a, self.call('GET', '/archive', edition_id=edition['edition_id'])['entries'][0]['permit_id'])
