from pathlib import Path
import re
import pandas as pd
import streamlit as st

ROOT = Path(__file__).parent
st.set_page_config(page_title='RentRight AI | Toronto', page_icon='🏡', layout='wide')
@st.cache_data
def load():
    return pd.read_csv(ROOT/'toronto_rent_reduction.csv', dtype={'unit':str})
df=load()
st.image(str(ROOT/'logo.jpg'), use_container_width=True)
st.caption('Independent civic data prototype • 2026 reporting year • Not affiliated with the City of Toronto')
page=st.sidebar.radio('Explore', ['Home','Check My Rent','Toronto Insights','RentRight Assistant'])
st.sidebar.markdown('[Official dataset](https://open.toronto.ca/dataset/tenant-notification-for-rent-reduction/)')

def norm(s):
    s=re.sub(r'[^A-Z0-9 ]',' ',str(s).upper())
    words={'ST':'STREET','RD':'ROAD','AVE':'AVENUE','BLVD':'BOULEVARD','DR':'DRIVE','W':'WEST','E':'EAST','N':'NORTH','S':'SOUTH'}
    return ' '.join(words.get(w,w) for w in s.split())

@st.cache_data
def address_index(addresses):
    return {a:norm(a) for a in addresses}

def lookup():
    q=st.text_input('Enter property address', placeholder='1584 Bloor Street West')
    rent=st.number_input('Current monthly rent (CAD)', min_value=0.0, value=2000.0, step=50.0)
    if not q.strip(): return
    index=address_index(tuple(df.full_address.dropna().unique()))
    key=norm(q)
    if not key: return
    exact=[a for a,n in index.items() if n==key]
    matches=exact or [a for a,n in index.items() if key in n]
    if not matches:
        st.warning('No matching address in this dataset. This does not establish eligibility.'); return
    if len(matches)>100:
        st.info('Please enter a more specific address.'); return
    address=st.selectbox('Confirm address',sorted(matches))
    rows=df[df.full_address==address]
    st.dataframe(rows[['unit_type','unit','political_ward','rent_reduction_pct','notice_status','notices_mailed_on','reason_notices_not_mailed']],hide_index=True)
    labels=[f"Record {r.id} | Unit {r.unit if pd.notna(r.unit) else 'not specified'} | {r.notice_status}" for r in rows.itertuples()]
    choice=st.selectbox('Select the applicable record',range(len(rows)),format_func=lambda i:labels[i],index=None if len(rows)>1 else 0)
    if choice is None: return
    row=rows.iloc[choice]; pct=row.rent_reduction_pct
    st.write('Notice status:',row.notice_status)
    if pd.isna(pct): st.info('No reduction percentage is listed for this record.'); return
    savings=rent*pct/100
    a,b,c=st.columns(3); a.metric('Listed reduction',f'{pct:.2f}%'); b.metric('Potential monthly savings',f'${savings:,.2f}'); c.metric('Annualized savings',f'${12*savings:,.2f}')
    st.write(f'Illustrative reduced monthly rent: **${rent-savings:,.2f}**')
    st.caption('Illustrative calculation only; confirm the applicable record, rent and legal eligibility independently.')

if page=='Home':
    st.title('Know your rights. Discover your savings.')
    st.write('Explore Toronto’s 2026 rent reduction notification data and estimate potential savings.')
    a,b,c=st.columns(3); a.metric('Dataset records',f'{len(df):,}'); b.metric('Notice mailed records',f'{df.notice_status.eq("Notice Mailed").sum():,}'); c.metric('Highest listed reduction',f'{df.rent_reduction_pct.max():.2f}%')
    st.info('Choose Check My Rent in the sidebar to get started.')
elif page=='Check My Rent':
    st.title('Check My Rent'); lookup()
elif page=='Toronto Insights':
    st.title('Toronto Insights')
    ward=df[df.political_ward.notna()].copy(); ward['Ward']=ward.political_ward.astype(int).astype(str)
    counts=ward[ward.notice_status.eq('Notice Mailed')].groupby('Ward').size().reindex(sorted(ward.Ward.unique(),key=int),fill_value=0)
    st.subheader('Notice mailed records by ward'); st.bar_chart(counts.rename('Records'))
    st.subheader('Notice status'); st.bar_chart(df.notice_status.value_counts())
    st.metric('Average listed reduction (non-missing)',f'{df.rent_reduction_pct.mean():.2f}%')
    st.caption('Counts refer to dataset records, not unique properties or tenants.')
else:
    st.title('RentRight Assistant'); st.caption('Rule-based FAQ assistant • Not connected to Databricks Genie')
    q=st.chat_input('Ask about rent reductions or notices')
    if q:
        with st.chat_message('user'): st.write(q)
        with st.chat_message('assistant'):
            s=q.lower()
            if re.search(r'\b(19\d{2}|20\d{2})\b',s) and any(y!='2026' for y in re.findall(r'\b(?:19\d{2}|20\d{2})\b',s)): answer='This dataset covers 2026 only.'
            elif 'notice' in s: answer='A missing notice does not necessarily mean you are ineligible. Use Check My Rent to view the listed status and reason, then consult the City for confirmation.'
            elif any(w in s for w in ['save','saving','calculate','address','eligible','qualify','rent']): answer='Use Check My Rent to enter your address, select the applicable record and enter monthly rent. Savings are illustrative and do not establish legal eligibility.'
            elif 'ward' in s: answer='Visit Toronto Insights for notice counts by ward.'
            else: answer='I can help with address lookup, illustrative savings, notices and ward statistics. Please choose a related question.'
            st.write(answer)
st.divider(); st.caption('Source: City of Toronto Open Data. Information only, not legal advice. No match or missing notice does not establish ineligibility.')
