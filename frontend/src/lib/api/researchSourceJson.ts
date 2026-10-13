/** Preserve large integer source epochs while checking Python manifest hashes. */
export function parseResearchSourceJson(source: string): unknown {
    if (source.length > 1_048_576) throw new SyntaxError('Source JSON exceeds its bound')
    let offset = 0
    const number = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y
    const fail = (): never => { throw new SyntaxError('Invalid source JSON') }
    const whitespace = () => { while (/[\t\n\r ]/.test(source[offset] || '\0')) offset += 1 }
    const string = (): string => {
        const start = offset++
        let escaped = false
        while (offset < source.length) {
            const char = source[offset++]
            if (escaped) { escaped = false; continue }
            if (char === '\\') { escaped = true; continue }
            if (char === '"') return JSON.parse(source.slice(start, offset)) as string
        }
        return fail()
    }
    const value = (depth: number): unknown => {
        if (depth > 64) return fail()
        whitespace()
        const char = source[offset]
        if (char === '"') return string()
        if (char === '{') {
            offset += 1; whitespace()
            const result: Record<string, unknown> = {}, keys = new Set<string>()
            if (source[offset] === '}') { offset += 1; return result }
            while (offset < source.length) {
                whitespace()
                if (source[offset] !== '"') return fail()
                const key = string()
                if (keys.has(key)) return fail()
                keys.add(key); whitespace()
                if (source[offset++] !== ':') return fail()
                // Define an own data field even for a key such as __proto__.
                Object.defineProperty(result, key, { value: value(depth + 1), enumerable: true, configurable: true, writable: true })
                whitespace()
                const separator = source[offset++]
                if (separator === '}') return result
                if (separator !== ',') return fail()
            }
            return fail()
        }
        if (char === '[') {
            offset += 1; whitespace()
            const result: unknown[] = []
            if (source[offset] === ']') { offset += 1; return result }
            while (offset < source.length) {
                result.push(value(depth + 1)); whitespace()
                const separator = source[offset++]
                if (separator === ']') return result
                if (separator !== ',') return fail()
            }
            return fail()
        }
        for (const [literal, parsed] of [['true', true], ['false', false], ['null', null]] as const) {
            if (source.startsWith(literal, offset)) { offset += literal.length; return parsed }
        }
        number.lastIndex = offset
        const match = number.exec(source)
        if (!match) return fail()
        offset += match[0].length
        const numeric = Number(match[0])
        if (!Number.isFinite(numeric)) return fail()
        if (!/[.eE]/.test(match[0]) && !Number.isSafeInteger(numeric)) return BigInt(match[0])
        return numeric
    }
    const result = value(0)
    whitespace()
    if (offset !== source.length) return fail()
    return result
}
