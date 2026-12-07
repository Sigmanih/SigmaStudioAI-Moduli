export async function bookRequest(path, body, signal) {
  const response = await fetch(`/api/creative/books${path}`, body === undefined ? { signal } : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
  });
  const result = await response.json();
  if (!response.ok || !result.success) throw new Error(result.error || 'Operazione sul libro non riuscita.');
  return result;
}
