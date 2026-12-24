function requestJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()

    request.open('GET', url)
    request.responseType = 'json'

    request.onload = () => {
      if (request.status < 200 || request.status >= 300) {
        reject(new Error(`La API respondió con estado ${request.status}.`))
        return
      }

      resolve(request.response as T)
    }

    request.onerror = () => reject(new Error('No fue posible conectar con la API.'))
    request.onabort = () => reject(new DOMException('Solicitud cancelada.', 'AbortError'))

    signal?.addEventListener(
      'abort',
      () => {
        request.abort()
      },
      { once: true },
    )

    request.send()
  })
}

export default requestJson
