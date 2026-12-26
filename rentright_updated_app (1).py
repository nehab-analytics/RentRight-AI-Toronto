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
st.image(str(ROOT/'logo.jpg'), width=650)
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


def verified_data_context(q, df):
    """Build a small, deterministic evidence packet from the local City dataset."""
    s = q.lower()
    facts = [
        f"Dataset reporting year: 2026.",
        f"Dataset records: {len(df):,}.",
        f"Records with Notice Mailed status: {int(df.notice_status.eq('Notice Mailed').sum()):,}.",
        f"Average listed rent reduction where present: {df.rent_reduction_pct.mean():.2f}%.",
        f"Highest listed rent reduction: {df.rent_reduction_pct.max():.2f}%.",
        "The dataset contains notification records, not verified tenant eligibility or each tenant's actual rent."
    ]

    years = re.findall(r"\b(?:for|in|during|year)\s+(19\d{2}|20\d{2})\b", s)
    if any(y != "2026" for y in years):
        facts.append("The requested year is outside the dataset coverage. Only 2026 data is available.")
        return "\n".join(facts)

    # Detect a property address after removing any rent amount.
    money = re.search(r"\$\s*([\d,]+(?:\.\d{1,2})?)", q) or re.search(
        r"\brent\s*(?:is|of|:|=)?\s*([\d,]+(?:\.\d{1,2})?)", s
    )
    clean = re.sub(r"\$\s*[\d,]+(?:\.\d{1,2})?", " ", q)
    if money and not money.group(0).startswith("$"):
        clean = re.sub(re.escape(money.group(0)), " ", clean, flags=re.I)

    key = " " + norm(clean) + " "
    index = address_index(tuple(df.full_address.dropna().unique()))
    matches = [a for a, n in index.items() if n and " " + n + " " in key]

    if matches:
        longest = max(len(index[a]) for a in matches)
        matches = [a for a in matches if len(index[a]) == longest]
        rows = df[df.full_address.isin(matches)]
        if len(rows) != 1:
            facts.append(
                f"Address match is ambiguous: {len(rows)} records match {', '.join(matches[:5])}. "
                "Do not calculate savings; ask the user to select the applicable unit/record in Check My Rent."
            )
        else:
            r = rows.iloc[0]
            facts.append(f"Matched property: {r.full_address}.")
            facts.append(f"Notice status: {r.notice_status}.")
            facts.append(f"Unit type: {r.unit_type}.")
            facts.append(f"Unit: {r.unit if pd.notna(r.unit) else 'not specified'}.")
            facts.append(f"Political ward: {r.political_ward if pd.notna(r.political_ward) else 'not listed'}.")
            if pd.notna(r.rent_reduction_pct):
                pct = float(r.rent_reduction_pct)
                facts.append(f"Listed rent reduction: {pct:.2f}%.")
                if money:
                    rent = float(money.group(1).replace(",", ""))
                    savings = rent * pct / 100
                    facts.append(f"User-provided monthly rent: ${rent:,.2f}.")
                    facts.append(f"Illustrative monthly difference: ${savings:,.2f}.")
                    facts.append(f"Illustrative annualized difference: ${savings*12:,.2f}.")
                    facts.append(f"Illustrative rent after applying listed percentage: ${rent-savings:,.2f}.")
            else:
                facts.append("No rent reduction percentage is listed for this record.")
            if pd.notna(r.reason_notices_not_mailed):
                facts.append(f"Reason notices not mailed: {r.reason_notices_not_mailed}.")
    elif any(term in s for term in ["ward", "notices", "notice", "average", "highest", "records", "dataset", "percentage", "reduction"]):
        if "ward" in s:
            ward = df[df.political_ward.notna()].copy()
            ward["Ward"] = ward.political_ward.astype(int).astype(str)
            counts = ward[ward.notice_status.eq("Notice Mailed")].groupby("Ward").size()
            facts.append("Notice-mailed record counts by ward: " + "; ".join(
                f"Ward {w}: {int(v):,}" for w, v in counts.sort_index(key=lambda x: x.astype(int)).items()
            ))
        facts.append("Counts are dataset records, not unique properties or tenants.")
    else:
        facts.append(
            "No specific property or dataset statistic was identified in the question. "
            "Do not invent a property result. Offer to look up a full Toronto property address or explain the dataset."
        )
    return "\n".join(facts)


def genie_assistant_answer(question, df, history):
    """Submit a question to Genie and poll for the completed response."""
    import time
    import requests
    try:
        host = str(st.secrets['DATABRICKS_HOST']).rstrip('/')
        token = str(st.secrets['DATABRICKS_TOKEN'])
        space = str(st.secrets['GENIE_SPACE_ID'])
    except (KeyError, FileNotFoundError):
        return 'Databricks credentials are missing from Streamlit Secrets.'
    base = f'{host}/api/2.0/genie/spaces/{space}'
    headers = {'Authorization': f'Bearer {token}'}
    def call(method, path, **kwargs):
        r = requests.request(method, base + path, headers=headers, timeout=30, **kwargs)
        r.raise_for_status()
        return r.json()
    try:
        content = ('Answer using the configured Toronto rental dataset. Do not invent facts or determine legal eligibility. '
                   'Savings are illustrative. Question: ' + question)
        conversation = st.session_state.get('genie_conversation_id')
        if conversation:
            result = call('POST', f'/conversations/{conversation}/messages', json={'content': content})
            message = result.get('message_id') or result.get('id')
        else:
            result = call('POST', '/start-conversation', json={'content': content})
            conversation = result.get('conversation_id') or result.get('conversation', {}).get('id')
            message = result.get('message_id') or result.get('message', {}).get('id')
        if not conversation or not message:
            return 'Genie returned an unexpected response. Check the API configuration.'
        st.session_state['genie_conversation_id'] = conversation
        path = f'/conversations/{conversation}/messages/{message}'
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            result = call('GET', path)
            status = result.get('status')
            if status == 'COMPLETED':
                parts = []
                for attachment in result.get('attachments', []):
                    if attachment.get('text', {}).get('content'):
                        parts.append(attachment['text']['content'])
                    query = attachment.get('query')
                    if query:
                        if query.get('description'):
                            parts.append(query['description'])
                        aid = attachment.get('attachment_id')
                        if aid:
                            data = call('GET', path + f'/attachments/{aid}/query-result')
                            statement = data.get('statement_response', data)
                            columns = statement.get('manifest', {}).get('schema', {}).get('columns', [])
                            rows = statement.get('result', {}).get('data_array', [])
                            if rows:
                                table = pd.DataFrame(rows[:20], columns=[c['name'] for c in columns] if columns else None)
                                st.dataframe(table, hide_index=True)
                                parts.append('Query results (up to 20 rows):\n' + table.to_string(index=False))
                return '\n\n'.join(parts) or 'Genie completed the request but returned no displayable answer.'
            if status in ('FAILED', 'CANCELLED', 'QUERY_RESULT_EXPIRED'):
                return f'Genie could not complete the request ({status}). Check your Genie space and SQL warehouse.'
            time.sleep(2)
        return 'Genie is taking too long. Please try again later.'
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else 'unknown'
        return f'Databricks API returned HTTP {code}. Check token, space permissions, API availability and usage limits.'
    except requests.RequestException:
        return 'Unable to reach Databricks. Please try again later.'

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
    st.title('RentRight Assistant')
    st.caption('AI-powered assistant using Databricks Genie • Answers depend on the configured Genie dataset')
    st.info('This assistant provides information only, not legal advice. Any savings estimate is illustrative and does not confirm eligibility.')

    if 'rentright_messages' not in st.session_state:
        st.session_state.rentright_messages = []

    for message in st.session_state.rentright_messages:
        with st.chat_message(message['role']):
            st.write(message['content'])

    enabled = st.secrets.get('GENIE_ENABLED', False) is True
    if not enabled:
        st.info('Genie is disabled pending API access and cost verification.')
    q = st.chat_input('Ask about a Toronto address, rent reductions, notices or wards', disabled=not enabled)
    if q:
        st.session_state.rentright_messages.append({'role': 'user', 'content': q})
        with st.chat_message('user'):
            st.write(q)
        with st.chat_message('assistant'):
            with st.spinner('RentRight AI is thinking...'):
                answer = genie_assistant_answer(
                    q, df, st.session_state.rentright_messages[:-1]
                )
            st.write(answer)
        st.session_state.rentright_messages.append({'role': 'assistant', 'content': answer})

    if st.session_state.rentright_messages:
        if st.button('Clear conversation'):
            st.session_state.rentright_messages = []
            st.session_state.pop('genie_conversation_id', None)
            st.rerun()
st.divider(); st.caption('Source: City of Toronto Open Data. Information only, not legal advice. No match or missing notice does not establish ineligibility.')
