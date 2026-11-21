"""Independent PDF workspaces, with the selected document exposed to the form."""
from copy import deepcopy
from .models import Project,DocumentState

FIELDS=('header','candidates','rows','header_reviewed','header_originals','supplied_fields_initialized','material_fields_version')


def state_from(project):
    return DocumentState(**{key:getattr(project,key) for key in FIELDS})


def store_active(project):
    key=project.active_document_id
    if key and key in project.document_states:
        state=project.document_states[key]
        for field in FIELDS:setattr(state,field,getattr(project,field))


def activate(project,document_id):
    store_active(project)
    if document_id not in project.document_states:return False
    project.active_document_id=document_id
    state=project.document_states[document_id]
    for field in FIELDS:setattr(project,field,getattr(state,field))
    return True


def put(project,document_id,view):
    state=state_from(view)
    old=project.document_states.get(document_id)
    if old:state.current_page=old.current_page
    project.document_states[document_id]=state
    if project.active_document_id==document_id:
        for field in FIELDS:setattr(project,field,getattr(state,field))


def view(project,document_id=None):
    store_active(project)
    key=document_id or project.active_document_id or next((d.id for d in project.documents if d.id in project.document_states),'')
    state=project.document_states.get(key)
    if state is None:return project
    return Project(documents=[d for d in project.documents if d.id==key],
                   **{field:getattr(state,field) for field in FIELDS})


def initialize(project):
    """Separate legacy combined sessions once, retaining accepted decisions."""
    if not project.documents:return False
    if not project.document_states:
        first=project.documents[0].id
        if len(project.documents)==1:
            project.document_states[first]=state_from(project)
        else:
            from .material_fields import split_field,field_key
            for doc in project.documents:
                candidates=[]
                for c in project.candidates:
                    owners={e.document_id for e in c.evidence if e.document_id}
                    if doc.id in owners or not owners and doc.id==first:
                        candidates.append(deepcopy(c) if len(owners)>1 else c)
                header={};originals={}
                for key,value in project.header.items():
                    selected=[c for c in project.candidates if c.field==key and c.selected and c.value==value]
                    owners={e.document_id for c in selected for e in c.evidence if e.document_id}
                    if doc.id in owners or not owners and doc.id==first:
                        header[key]=value
                        if key in project.header_originals:originals[key]=project.header_originals[key]
                slots=sorted({p[1] for key in [*header,*[c.field for c in candidates]] if (p:=split_field(key))})
                mapping={old:new for new,old in enumerate(slots,1)}
                def local(key):
                    part=split_field(key)
                    return field_key(part[0],mapping[part[1]],part[2]) if part else key
                header={local(k):v for k,v in header.items()};originals={local(k):v for k,v in originals.items()}
                for c in candidates:c.field=local(c.field)
                rows=[r for r in project.rows if r.document_id==doc.id or not r.document_id and doc.id==first]
                project.document_states[doc.id]=DocumentState(header,candidates,rows,project.header_reviewed,originals,
                    project.supplied_fields_initialized,project.material_fields_version)
    for doc in project.documents:project.document_states.setdefault(doc.id,DocumentState())
    key=project.active_document_id if project.active_document_id in project.document_states else project.documents[0].id
    # Loading serialized aliases must never overwrite the stored selected state.
    project.active_document_id=''
    activate(project,key)
    return True


def upgrade(project):
    initialize(project)
    from .material_groups import upgrade_material_fields
    if not project.document_states:return upgrade_material_fields(project)
    changed=False
    for document in project.documents:
        scoped=view(project,document.id)
        changed=upgrade_material_fields(scoped) or changed
        put(project,document.id,scoped)
    return changed
