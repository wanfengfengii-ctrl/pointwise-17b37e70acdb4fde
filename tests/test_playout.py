from tests.support import BroadcastCase


class PlayoutTests(BroadcastCase):
    def test_n4_one_receipt_before_and_after_completion_and_reopen(self):
        permit = self.permit('D', [4, 8])
        self.advance(4)
        started = self.air(permit)
        receipt = started['receipt']
        self.assertEqual((4, 8, 'D', 'r1'), (receipt['actual_start'], receipt['end'], receipt['asset_id'],
                                             receipt['asset_revision']))
        self.assertEqual(started, self.air(permit))
        self.assertEqual(receipt, self.status(permit)['receipt'])
        self.advance(8)
        self.assertEqual(8, self.status(permit)['completed_at'])
        self.assertEqual(started, self.air(permit))
        self.reopen()
        self.assertEqual(started, self.air(permit))
        state = self.call('GET', '/performance')
        self.assertEqual([receipt], state['completed'])
        self.assertEqual([], state['active'])
        self.assertEqual(8, state['beat'])

    def test_n4_before_start(self):
        permit = self.permit('D', [4, 8])
        self.assertEqual({'state': 'not_started'}, self.status(permit))
        queued = self.air(permit, 202)
        self.assertEqual(queued, self.air(permit, 202))
        self.assertEqual({'state': 'not_started'}, self.status(permit))
        self.reopen()
        self.assertEqual([], self.advance(3)['events'])
        self.assertEqual({'state': 'not_started'}, self.status(permit))
        events = self.advance(4)['events']
        self.assertEqual(1, len(events))
        self.assertEqual('started', events[0]['state'])
        self.assertEqual(4, events[0]['receipt']['actual_start'])
        self.assertEqual(events[0]['receipt'], self.status(permit)['receipt'])

    def test_n4_beat_order(self):
        e = self.permit('E', [8, 9])
        d = self.permit('D', [4, 8])
        overlapping = self.permit('C', [4, 6])
        for permit in (d, overlapping, e):
            self.air(permit, 202)
        events = self.advance(10)['events']
        sequence = [(event['beat'], event['state'], (event.get('receipt') or event)['permit_id']) for event in events]
        self.assertEqual([(4, 'started', d), (4, 'unplayable', overlapping), (8, 'completed', d),
                          (8, 'started', e), (9, 'completed', e)], sequence)
        self.assertEqual({'state': 'not_started'}, self.status(overlapping))
        self.assertEqual({'error': 'clock_would_reverse'}, self.call('POST', '/advance', 409, beat=9))
        self.assertEqual({'error': 'beat_out_of_range'}, self.call('POST', '/advance', 400, beat=13))
        self.assertEqual(10, self.call('GET', '/performance')['beat'])
