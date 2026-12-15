"""The Secrets scene: Vault goes away and the gateway keeps its secret.

  /integrations/secrets   cut the link to Vault, see the Mustry Secrets module answer from its
                          cache while the same Vault without a cache fails, then rotate the key

The page shows what application.vault.state() returns. It never gets the key, only the
first eight characters of its hash.
"""
from view_primitives import *

ROUTE=('/integrations/secrets','Secrets','Pages/Integrations/Secrets')
# The comparison has two rows: it does not need the grids' minimum height.
CSS='''
.psc-Demo\\/ShortGrid { min-height:0; }
'''
EMPTY={'down':False,'linkText':'','canRotate':False,'erpText':'','cachedDuring':'','plainDuring':'','lanes':[],'audit':[]}

def build(kit):
    cut=kit.wide(button('Cut','Cut the link to Vault',script=kit.act("links.cut('vault')",'Link to Vault')))
    cut['propConfig']={'position.display':expr('!{view.custom.state.down}')}
    restore=kit.wide(button('Restore','Restore the link',script=kit.act("links.restore('vault')",'Link to Vault')))
    restore['propConfig']={'position.display':prop('view.custom.state.down')}
    rotate=kit.wide(button('Rotate','Rotate the key',script=kit.act('vault.rotate()','ERP API key'),classes='Demo/QuietButton'))
    rotate['propConfig']={'props.enabled':prop('view.custom.state.canRotate')}
    controls=panel('Try','Break it','The outage lasts two minutes and ends by itself. Everyone on the demo sees the same outage.',[
        flex('Buttons',[cut,restore,rotate],'row','Demo/Filters'),
        flex('Facts',[kit.fact('Link','Link to Vault','view.custom.state.linkText'),kit.fact('Erp','Key the ERP accepts','view.custom.state.erpText')],'row','Demo/Wrap')],basis='420px')
    setup=panel('Setup','What is configured','The module adds secret provider types to Ignition. A database connection, a device or a script then names a provider and a secret, as it does for any other provider.',[
        label('Steps','1. Vault holds one secret: the API key of a fictional ERP. It holds nothing of this demo itself.\n2. The module\'s provider type HashiCorp Vault is configured twice, on the same link to the same Vault.\n3. VaultCached keeps a value 30 seconds in memory and an encrypted copy on disk. When Vault does not answer, it serves that copy. Every 10 seconds it asks Vault for the key\'s version number.\n4. VaultUncached has all of that switched off. It stands for an integration without a cache.\n5. Every 5 seconds a gateway script asks both providers for the key and signs in to the ERP with it.','Demo/Steps'),
        label('Staged','The ERP is a stand-in: a table in the demo database that knows the hash of the key it accepts. Vault runs in memory. The gateway\'s token for the providers can only read, and the token behind the rotate button can only write this one key.','Demo/Muted')],basis='420px')
    lanes=kit.tint(kit.tint(kit.grid('Lanes','view.custom.state.lanes',[('provider','Provider',150),('cache','Cache',280),('key','Key',110),('version','Version',90),('fingerprint','Fingerprint',120),('from','Served from',190),('age','Read from Vault',140),('erp','Sign-in at the ERP',260)],key='provider',height='136px'),
        'key',[('Resolved','#3f4a54','#eef1f3'),('No key','#b23b34','#fbeceb')],'The first sign-in is on its way.'),
        'erp',[('Signed in','#3f4a54','#eef1f3'),('Signed in with the previous key','#b57a17','#fdf3e0'),('Refused: this key is out of date','#b23b34','#fbeceb'),('No key, no sign-in','#b23b34','#fbeceb')],'The first sign-in is on its way.')
    lanes['props']['config']['showToolbar']=False;lanes['props']['style']['classes']='Demo/DataGrid Demo/ShortGrid'
    audit=kit.tint(kit.grid('Audit','view.custom.state.audit',[('at','Time',120),('provider','Provider',200),('action','What the module did',300),('detail','Detail',640)],key='id',height='420px'),
        'action',[('Read from Vault','#3f4a54','#eef1f3'),('Served from memory','#5d666e','#f1f3f5'),('Served the last good copy','#b57a17','#fdf3e0'),('Failed','#b23b34','#fbeceb'),('Rotation noticed','#23282d','#e2e6e9')],'Nothing yet. The first sign-in is on its way.')
    kit.page(ROUTE[2],'Secrets','A gateway needs keys and passwords that live in a secret store. Cut the link to the store and see what still works.',[
        flex('Top',[controls,setup],'row','Demo/Wrap'),
        panel('Compare','The same key through both providers','The value itself is never shown, only the start of its hash. "Read from Vault" is how long ago this provider last got the key from Vault itself.',[lanes],grow=0),
        flex('Counts',[kit.fact('Cached','During the last outage, with the cache','view.custom.state.cachedDuring'),kit.fact('Plain','During the last outage, without a cache','view.custom.state.plainDuring')],'row','Demo/Wrap'),
        panel('AuditPanel','What the module recorded','The module\'s own audit trail: every read of the key, where the answer came from, and every rotation it noticed. After a rotation the ERP accepts the previous key for one more minute.',[audit],grow=0)],
        custom={'state':EMPTY},config={'custom.state':kit.struct_binding({'tick':'now(2000)'},'\treturn application.vault.state()')},live_header=False)
