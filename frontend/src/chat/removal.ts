type Removal = { at_id: string; expected?: string[] }
export async function confirmRemoval(id: string, submit: (data: Removal) => Promise<{ affected_ids?: string[] }>) {
  const { affected_ids } = await submit({ at_id: id })
  if (!affected_ids?.length || !window.confirm(`将永久删除选中路径中的 ${affected_ids.length} 条消息，包括受影响的后续内容。确定删除？`)) return false
  await submit({ at_id: id, expected: affected_ids })
  return true
}
