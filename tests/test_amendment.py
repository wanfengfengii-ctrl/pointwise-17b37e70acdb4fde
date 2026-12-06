from http.client import RemoteDisconnected

from program.runtime import http_json, running
from tests.support import BroadcastCase, OLD, REVISED, Relay


class AmendmentTests(BroadcastCase):
    def test_n5_active_tail_and_settled_replay(self):
        d = self.permit('D', [4, 8])
        self.advance(4)
        first = self.air(d)['receipt']
        refusal = self.amend(409)
        self.assertEqual('conflict', refusal['state'])
        self.assertEqual([first['start_id']], refusal['blocking_start_ids'])
        self.assertEqual(OLD, self.formal()['windows'])
        self.advance(7)
        self.assertEqual('started', self.status(d)['state'])
        self.advance(8)
        self.assertEqual(8, self.status(d)['completed_at'])
        self.reopen()
        self.assertEqual(refusal, self.amend(409))
        self.assertEqual(refusal, self.call('GET', '/amend', 409, request_id='R'))
        self.assertEqual(first, self.air(d)['receipt'])
        self.assertEqual(OLD, self.formal()['windows'])

    def test_n5_unavailable_read_leaves_formal_table_and_can_resume(self):
        self.link.mode = 'down'
        pending = self.amend(202)
        self.assertEqual('pending', pending['state'])
        self.assertEqual(OLD, pending['windows'])
        self.assertEqual(OLD, self.formal()['windows'])
        self.assertEqual(pending, self.call('GET', '/amend', 202, request_id='R'))
        self.assertEqual('request_mismatch', self.amend(409, windows=OLD)['error'])
        self.reopen()
        settled = self.call('GET', '/amend', request_id='R')
        self.assertEqual('confirmed', settled['state'])
        self.assertEqual(REVISED, self.formal()['windows'])

    def test_n5_lost_start_reply_and_e_plays_while_amendment_is_pending(self):
        d = self.permit('D', [4, 8])
        e = self.permit('E', [8, 9])
        self.air(e, 202)
        self.advance(4)
        public_relay = Relay(self.base)
        public_relay.mode = 'drop'
        with running(public_relay.server):
            with self.assertRaises(RemoteDisconnected):
                http_json(public_relay.url, 'POST', '/air', {'show_id': self.show_id, 'permit_id': d})
        actual = self.status(d)['receipt']
        self.assertEqual(4, actual['actual_start'])
        self.link.mode = 'down'
        self.assertEqual('pending', self.amend(202)['state'])
        self.assertEqual(OLD, self.formal()['windows'])
        self.advance(8)
        self.assertEqual(8, self.status(d)['completed_at'])
        first_e = self.status(e)['receipt']
        self.assertEqual(8, first_e['actual_start'])
        self.assertEqual('pending', self.call('GET', '/amend', 202, request_id='R')['state'])
        self.reopen()
        decision = self.call('GET', '/amend', 409, request_id='R')
        self.assertEqual('conflict', decision['state'])
        self.assertEqual([actual['start_id']], decision['blocking_start_ids'])
        self.assertEqual(OLD, self.formal()['windows'])
        self.assertEqual(actual, self.air(d)['receipt'])
        self.assertEqual(first_e, self.air(e)['receipt'])
        self.advance(12)
        self.assertEqual(['D', 'E'], self.archived_assets(self.call('POST', '/close')))

    def test_n6_confirmed_table_filters_old_permits_individually(self):
        d = self.permit('D', [4, 8])
        e = self.permit('E', [8, 9])
        self.assertEqual('confirmed', self.amend()['state'])
        self.advance(4)
        self.assertEqual({'error': 'unplayable'}, self.air(d, 409))
        self.assertEqual({'state': 'not_started'}, self.status(d))
        self.advance(8)
        self.assertEqual(8, self.air(e)['receipt']['actual_start'])
        self.advance(12)
        self.assertEqual(['E'], self.archived_assets(self.call('POST', '/close')))

    def test_n6_dropped_amendment_reply_with_queued_old_delivery(self):
        d = self.permit('D', [4, 8])
        e = self.permit('E', [8, 9])
        self.air(d, 202)
        self.air(e, 202)
        self.link.mode = 'drop'
        self.assertEqual('pending', self.amend(202)['state'])
        self.assertEqual(OLD, self.formal()['windows'])
        events = self.advance(4)['events']
        self.assertEqual([{'beat': 4, 'state': 'unplayable', 'permit_id': d}], events)
        self.assertEqual({'error': 'unplayable'}, self.air(d, 409))
        self.assertEqual({'state': 'not_started'}, self.status(d))
        self.advance(8)
        e_receipt = self.status(e)['receipt']
        self.assertEqual(8, e_receipt['actual_start'])
        self.assertEqual(OLD, self.formal()['windows'])
        self.reopen()
        original = self.call('GET', '/amend', request_id='R')
        self.assertEqual('confirmed', original['state'])
        self.assertEqual(REVISED, self.formal()['windows'])
        self.assertEqual(e_receipt, self.air(e)['receipt'])
        self.assertEqual(original, self.amend())
        self.advance(12)
        self.assertEqual(['E'], self.archived_assets(self.call('POST', '/close')))

    def test_n6_request_mismatch_after_reopen_preserves_exact_parameters(self):
        first = self.amend()
        self.reopen()
        self.assertEqual(first, self.amend())
        self.assertEqual({'error': 'request_mismatch'}, self.amend(409, windows=[[0, 4], [7, 8], [9, 12]]))
        self.assertEqual({'error': 'request_mismatch'}, self.amend(409, windows=[[6, 7], [0, 4], [9, 12]]))
        later = self.amend(request='second', windows=OLD)
        self.assertEqual(3, later['version'])
        self.assertEqual(first, self.call('GET', '/amend', request_id='R'))
        self.assertEqual(OLD, self.formal()['windows'])
