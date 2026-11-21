"""The documented grid syntax is a constraint, never a digit repair rule."""
LETTERS=list('АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ')
def properties():
 out={}
 for n in (1,2):
  out[f'grid{n}']={'type':'string','pattern':'^[0-9]{2}$'}
  out[f'axis{n}']={'type':'string','enum':LETTERS}
  out[f'offset{n}']={'type':'string','pattern':'^[0-9]+[.,][0-9]+$'}
 return out

def text(answer):
 if isinstance(answer.get('text'),str):return answer['text']
 return '\n'.join(str(answer.get(f'grid{n}',''))+str(answer.get(f'axis{n}',''))+'+'+str(answer.get(f'offset{n}','')) for n in (1,2))
