"""Search observed controls without guessing new element identities."""
import re


def editable_control(control_type, writable_value=False, read_only=False):
    # ValuePattern also exists on lists, toggles and buttons in Chromium.
    # A writable value alone is not proof of a text-entry surface.
    return not read_only and (control_type==50004 or
                             (writable_value and control_type in (50003,50025,50030)))


def input_candidates(controls, purpose):
    if purpose not in ('message','search','text'):
        raise ValueError('Input purpose must be message, search, or text.')
    fields=[c for c in controls if not c.get('password') and not c.get('read_only') and
            (c.get('is_editable') or c.get('type','').casefold() in ('edit','text box'))]
    def kind(c):
        label=' '.join(str(c.get(k,'')) for k in ('name','help','automation_id','aria')).casefold()
        if any(word in label for word in ('search','find','what do you want to play','بحث')):return 'search'
        if any(word in label for word in ('message','reply','compose','chat','رسالة','رد')):return 'message'
        return 'text'
    ranked=[]
    for c in fields:
        role=kind(c)
        if purpose!='text' and role not in (purpose,'text'):continue
        ranked.append({**c,'input_kind':role,'purpose_match':role==purpose})
    return sorted(ranked,key=lambda c:not c['purpose_match'])


def select_controls(controls, query):
    if not query:return controls, None
    text=query.casefold().strip()
    matches=[c for c in controls if text in ' '.join(str(c.get(k,'')) for k in ('name','value','type')).casefold()]
    if text in ('search','search box','search field','search input'):
        fields=[c for c in controls if not c.get('password') and
                (c.get('is_editable') or c.get('type','').casefold() in ('edit','combo box','text box')) and
                any(label in c.get('name','').casefold() for label in ('search','what do you want to play','what do you want to listen'))]
        if fields:
            return fields, 'Search input found. Use type_text with the requested search terms; clicking Search repeatedly does not enter a query.'
        if matches:
            return matches, ('Only non-editable Search controls matched. Clicking one does not type the search terms. '
                             'Inspect once without a query for the actual input; if unavailable, use a fresh screenshot '
                             'to find the field and type_keys after focusing it. Do not keep invoking the Search button.')
    # Model descriptions such as "chat composer input" rarely occur verbatim
    # in accessibility labels. Resolve only this well-defined semantic family.
    composer=bool(re.fullmatch(r'(?:chat\s+|message\s+|text\s+)*(?:composer|input|text ?box|message field)(?:\s+(?:input|field|box))?',text))
    if composer:
        edits=[c for c in controls if not c.get('password') and
               (c.get('is_editable') or c.get('type','').casefold() in ('edit','text box'))]
        preferred=[c for c in edits if any(w in c.get('name','').casefold() for w in ('message','chat','reply'))]
        if preferred or edits:
            return preferred or edits, 'Editable candidates for your composer search. Verify the recipient and label before typing.'
    if matches:return matches,None
    candidates=[c for c in controls if not c.get('password') and not c.get('read_only') and
                (c.get('is_editable') or c.get('type','').casefold() in ('edit','text box'))][:20]
    return candidates, ('No exact label matched. These are alternative observed controls, NOT matches. '
                        'Choose only if their actual labels fit; otherwise inspect a screenshot instead of repeating synonyms.')


def remember_controls(cache, handle, observed):
    """A new filtered search does not erase other controls just inspected."""
    saved=cache.setdefault(handle,{})
    saved.update({c['index']:c for c in observed})
    if len(saved)>5000:
        cache[handle]={c['index']:c for c in observed}
