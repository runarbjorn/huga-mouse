import os
import queue
import threading
import unittest
from unittest.mock import patch


class InputLatency(unittest.TestCase):
    def samples(self, states, age):
        from hugamus import input_samples
        events = queue.SimpleQueue()
        for i, (buttons, count) in enumerate(states):
            events.put((1 + i*.01, (buttons, [(i, 0, 50)]*count)))
        events.put((2, OSError('disconnected')))
        with patch('hugamus.time.monotonic', return_value=1+age):
            result = list(input_samples(events))
        self.assertIsInstance(result.pop()[1], OSError)
        return [round((stamp-1)*100) for stamp, _ in result]

    def test_delayed_motion_keeps_edges_and_latest_position(self):
        states = [(12,1)]*4 + [(4,1)]*3 + [(12,1)]*2 + [(12,0),(12,1)]
        self.assertEqual(self.samples(states,.11), [0,3,4,6,7,8,9,10])

    def test_fresh_and_stale_frames_are_not_collapsed(self):
        for age in (.021,.2):
            self.assertEqual(self.samples([(12,1)]*3,age), [0,1,2])

    @unittest.skipUnless(os.name=='nt','Windows scheduler')
    def test_worker_priority(self):
        import windows
        kernel=windows.K
        kernel.GetThreadPriority.argtypes=(windows.w.HANDLE,)
        def priority():
            return kernel.GetThreadPriority(kernel.GetCurrentThread())
        kernel.GetCurrentThread.restype=windows.w.HANDLE
        before=priority()
        observed=[]
        def worker():
            observed.append((windows.prioritize_input(),priority()))
        thread=threading.Thread(target=worker)
        thread.start()
        thread.join()
        self.assertEqual(observed,[(True,1)])
        self.assertEqual(priority(),before)
