import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
from pptx import Presentation

days = {
    'Day 1': r'Input\DTO_Bootcamp\DTO Boot Camp Day 1.pptx',
    'Day 2': r'Input\DTO_Bootcamp\DTO Boot Camp Day 2 - ITIL Training_No Content.pptx',
    'Day 4': r'Input\DTO_Bootcamp\DTO Boot Camp Day 4.pptx',
}

for day, path in days.items():
    prs = Presentation(path)
    print(f'=== {day}: {len(prs.slides)} slides ===')
    # Print section titles (slides with short bold text / title placeholders)
    for i, slide in enumerate(prs.slides):
        texts = []
        for shape in slide.shapes:
            if hasattr(shape, 'text') and shape.text.strip():
                t = shape.text.strip().replace('\n', ' ')[:100]
                texts.append(t)
        combined = ' >> '.join(texts[:2])
        if combined and len(combined) > 5:
            print(f'  [{i+1:03d}] {combined[:140]}')
    print()
