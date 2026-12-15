# -*- coding: utf-8 -*-
import os
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src=r"C:\Windows\Fonts\NotoSansSC-VF.ttf"
out=os.path.join(ROOT,"generator","assets","NotoSansSC-Light.ttf")
if not os.path.exists(out):
    f=TTFont(src)
    inst=instantiateVariableFont(f,{"wght":300},inplace=False,updateFontNames=True)
    inst.save(out)
print("font",out,os.path.getsize(out))
