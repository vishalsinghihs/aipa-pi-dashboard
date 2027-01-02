"""The ITI Session 11/12 Session 10 TFLite box classifier, adapted per tracked box."""
from __future__ import annotations
import hashlib
import io
import threading
from pathlib import Path
from time import perf_counter
import cv2
import numpy as np

ROOT=Path(__file__).resolve().parent.parent
MODEL_SHA256='1cc3d74555de12d07beeb362012fb999265ec85264f7e6ed60b758586eb86b29'

class BoxClassifier:
    """Same 48x36 RGB FP32 model and 0.80 class threshold as ITI Session 11."""
    def __init__(self, model_path=None):
        self.path=Path(model_path) if model_path else ROOT/'models'/'session10_box_model.tflite'
        self.lock=threading.RLock();self.interpreter=None;self.inp=None;self.out=None
        self.digest=None;self.runtime=None;self.status='Session 11 box model not loaded.'
    def info(self):
        return dict(ready=self.interpreter is not None,status=self.status,path=self.path.name,
                    sha256=self.digest,classes=['Damaged','Perfect'],threshold=.80,runtime=self.runtime)
    @property
    def ready(self):return self.interpreter is not None
    def load(self, approved=False, interpreter_type=None):
        if not approved:raise ValueError('Confirm loading the included ITI Session 11 box model.')
        if self.interpreter is not None:return self.info()
        if not self.path.is_file():raise ValueError(f'Included TFLite model is missing: {self.path}')
        digest=hashlib.sha256(self.path.read_bytes()).hexdigest()
        if digest!=MODEL_SHA256:raise ValueError('Included ITI box model checksum does not match the verified file.')
        if interpreter_type is None:
            try:
                from ai_edge_litert.interpreter import Interpreter
                runtime='ai-edge-litert'
            except ImportError:
                try:
                    from tflite_runtime.interpreter import Interpreter
                    runtime='tflite-runtime'
                except ImportError:
                    try:
                        from tensorflow import lite
                        Interpreter=lite.Interpreter;runtime='tensorflow-lite'
                    except ImportError as exc:
                        raise ValueError('TFLite runtime is missing. Install ai-edge-litert in the AIPA .venv, then restart Flask.') from exc
        else:Interpreter=interpreter_type;runtime='test interpreter'
        try:
            it=Interpreter(model_path=str(self.path),num_threads=2)
            it.allocate_tensors();ins=it.get_input_details();outs=it.get_output_details()
            if (len(ins)!=1 or len(outs)!=1 or tuple(ins[0]['shape'])!=(1,36,48,3)
                    or ins[0]['dtype']!=np.float32 or tuple(outs[0]['shape'])!=(1,2)
                    or outs[0]['dtype']!=np.float32):
                raise ValueError('Unexpected model tensor format; expected float32 RGB 48×36 and two class scores.')
        except ValueError:raise
        except Exception as exc:raise ValueError(f'Could not load the included TFLite model ({type(exc).__name__}).') from exc
        self.inp,self.out,self.interpreter=ins[0],outs[0],it;self.digest=digest;self.runtime=runtime
        self.status='ITI Session 11/12 model loaded · Perfect/Damaged · confidence threshold 80%.'
        return self.info()
    def score(self,pixels):
        with self.lock:
            if self.interpreter is None:raise ValueError('Load the included ITI box model first.')
            a=np.ascontiguousarray(pixels,dtype=np.float32).reshape(1,36,48,3)
            self.interpreter.set_tensor(self.inp['index'],a)
            start=perf_counter();self.interpreter.invoke();ms=(perf_counter()-start)*1000
            scores=self.interpreter.get_tensor(self.out['index'])[0]
            if (not np.all(np.isfinite(scores)) or np.any(scores<0) or np.any(scores>1)
                    or not np.isclose(scores.sum(),1,atol=.001)):
                raise ValueError('Session 11 model returned invalid class scores.')
            return float(scores[1]),ms
    def classify(self,frame,d):
        if self.interpreter is None:return ('UNKNOWN','Load the included ITI Session 11 model first',None)
        if d.get('ambiguous'):return ('UNKNOWN','Overlapping or ambiguous box',None)
        try:
            ok,buf=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,92])
            if not ok:return ('UNKNOWN','Could not prepare camera image',None)
            from PIL import Image,ImageOps
            with Image.open(io.BytesIO(buf.tobytes())) as im:
                rgb=ImageOps.exif_transpose(im).convert('RGB')
                fitted=ImageOps.fit(rgb,(48,36),method=Image.Resampling.BILINEAR)
                pixels=np.asarray(fitted,dtype=np.float32)
            perfect_score,ms=self.score(pixels)
            confidence=max(perfect_score,1-perfect_score)
            label='UNKNOWN' if confidence<.80 else ('PERFECT' if perfect_score>=.5 else 'DAMAGED')
            reason=f'ITI Session 11 · perfect score {perfect_score:.3f} · {ms:.1f} ms'
            return label,reason,confidence
        except Exception as exc:
            return ('UNKNOWN',f'ITI box inference failed ({type(exc).__name__})',None)
