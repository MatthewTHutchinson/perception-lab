import numpy as np
from perception_lab.run_analysis import summarize


def test_comparison_breaks_at_missing_frames_and_world_resets():
    rows = []
    for i in range(6):
        r = {'t':i*.1,'segment':'a' if i < 4 else 'b',
             'world_from_camera':np.eye(4).tolist(),'processing_ms':1}
        if i != 2:
            r.update(raw_position=[1,2,3],position=[1.03,2,3])
        rows.append(r)
    m,t,raw,output,intervals = summarize(rows)
    assert [x.tolist() for x in intervals] == [[0,1],[3],[4,5]]
    assert m['estimated_frames'] == 5
    assert np.isclose(m['raw_to_output_rms_cm'], 3)
    assert np.isnan(raw[2]).all()


def test_empty_tracking_is_not_zero_error():
    r = {'t':0,'segment':'a','world_from_camera':np.eye(4).tolist(),'processing_ms':1}
    m,*_ = summarize([r,dict(r,t=.1)])
    assert m['estimated_frames'] == 0
    assert m['raw_to_output_rms_cm'] is None
