"""Regenerate the report figures from saved pilot results. Requires matplotlib."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
ROOT=Path(__file__).resolve().parents[1]
A=json.loads((ROOT/'analysis/pilot_results.json').read_text())
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'pdf.fonttype':42,'ps.fonttype':42,'axes.spines.top':False,'axes.spines.right':False})
methods=['transcript','generated_summary','tracker','reference_summary','question_only']
labels=['Full transcript','Generated summary','Structured tracker','Reference summary','No-conversation control']
colors=['#245B78','#248176','#C37928','#82919B','#55545D']
lookup={(r['domain'],r['method']):r for r in A['summary'] if r['split']=='pilot'}
fig,axs=plt.subplots(1,2,figsize=(9.1,3.25),sharey=True)
for ax,domain,title in zip(axs,['meetingbank','synthetic'],['Public meetings','Synthetic conversations']):
 for y,m,color in zip(range(5),methods,colors):
  row=lookup.get((domain,m))
  if row:
   assert row['n']==24
   ax.barh(y,row['correct'],height=.56,color=color,zorder=3)
   ax.text(row['correct']+.45,y,f"{row['correct']}/24",va='center',fontsize=9)
  else: ax.text(.45,y,'Not available',va='center',color='#697780',fontsize=9,style='italic')
 ax.set_title(title,loc='left',fontweight='bold',pad=12)
 ax.set_xlim(0,28);ax.set_xticks([0,6,12,18,24]);ax.set_xlabel('Correct answers (24 questions)')
 ax.set_yticks(range(5),labels);ax.tick_params(axis='y',length=0,pad=7)
 ax.grid(axis='x',color='#DEE3E6',lw=.6,zorder=0);ax.spines['left'].set_visible(False);ax.spines['bottom'].set_color('#AAB4BB')
axs[0].invert_yaxis();fig.subplots_adjust(left=.25,right=.97,bottom=.20,top=.84,wspace=.22)
fig.savefig(ROOT/'figures/qa_results.pdf',bbox_inches='tight')
fig.savefig(ROOT/'figures/qa_results.png',dpi=220,bbox_inches='tight');plt.close(fig)

fig,ax=plt.subplots(figsize=(9.1,3.55));ax.set_xlim(0,1);ax.set_ylim(0,1);ax.axis('off')
def box(x,y,w,h,color):
 ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.012,rounding_size=0.012',facecolor=color,edgecolor='#CBD4D9',lw=.8))
box(.015,.26,.455,.69,'#F0F4F6');box(.53,.26,.455,.69,'#F8F2E9')
ax.text(.035,.90,'SOURCE: MEETING EXCERPT mb_00',fontsize=10,fontweight='bold',va='top',color='#245B78')
ax.text(.035,.79,'Preceding item:',fontsize=10,fontweight='bold',va='top')
ax.text(.035,.715,'"Motion carries. Thank you. Next item, please"',fontsize=9.5,va='top')
ax.text(.035,.585,'Current item:',fontsize=10,fontweight='bold',va='top')
ax.text(.035,.51,'"Recommendation to authorize the city manager\nto execute all documents"',fontsize=9.5,va='top',linespacing=1.45)
ax.text(.55,.90,'STORED TRACKER RECORD',fontsize=10,fontweight='bold',va='top',color='#97591E')
ax.text(.55,.79,'Owner: city manager\nAction: execute the documents\nStatus: active\nUncertainty: none\nEvidence includes: "Motion carries"',fontsize=10,va='top',linespacing=1.5)
ax.annotate('',xy=(.525,.63),xytext=(.48,.63),arrowprops={'arrowstyle':'->','color':'#657781','lw':1.4})
box(.015,.02,.97,.17,'#E8F2EE')
ax.text(.035,.15,'QA score: 3/3',fontsize=11,fontweight='bold',va='top',color='#216852')
ax.text(.235,.15,'The answers pass, but the record still needs correction.',fontsize=10.5,va='top')
ax.text(.235,.08,'Authorization is not acceptance; the quoted vote belongs to the prior item.',fontsize=9.5,va='top',color='#485A64')
fig.subplots_adjust(left=.01,right=.99,bottom=.02,top=.98)
fig.savefig(ROOT/'figures/record_failure.pdf',bbox_inches='tight')
fig.savefig(ROOT/'figures/record_failure.png',dpi=220,bbox_inches='tight');plt.close(fig)
print('Generated two figures in PDF and PNG formats.')
