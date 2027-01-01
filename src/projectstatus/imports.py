"""Which Python files import which, and where they go around in circles."""
import ast
from collections import defaultdict


def graph(project):
    """{file: set of project files it imports}."""
    modules = {}
    for file in project.files:
        if file.language == "Python":
            parts = file.path.rsplit(".", 1)[0].split("/")
            if parts[-1] == "__init__":
                parts.pop()
            # "src/app/main.py" can be imported as src.app.main, app.main or main.
            for start in range(len(parts)):
                modules.setdefault(".".join(parts[start:]), set()).add(file.path)

    def find(name, near):
        """The project file for a module name. With several, the one closest by."""
        options = modules.get(name)
        if not options:
            return None
        folder = near.split("/")[:-1]
        return max(sorted(options), key=lambda p: _shared(folder, p.split("/")[:-1]))

    links = {}
    for file, tree in project.python():
        package = file.path.split("/")[:-1]
        targets = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                targets.update(find(a.name, file.path) for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    above = package[:len(package) - node.level + 1]
                    base = ".".join([*above, *filter(None, [node.module])])
                for alias in node.names:
                    inner = find(f"{base}.{alias.name}".strip("."), file.path)
                    targets.add(inner or find(base, file.path))
        links[file.path] = targets - {None, file.path}
    return links


def _shared(a, b):
    count = 0
    for x, y in zip(a, b):
        if x != y:
            break
        count += 1
    return count


def circles(links):
    """Groups of files that import each other, found with Tarjan's algorithm."""
    index, low, on_stack, stack, result = {}, {}, set(), [], []

    def visit(start):
        work = [(start, iter(sorted(links.get(start, ()))))]
        index[start] = low[start] = len(index)
        stack.append(start)
        on_stack.add(start)
        while work:
            node, rest = work[-1]
            for target in rest:
                if target not in index:
                    index[target] = low[target] = len(index)
                    stack.append(target)
                    on_stack.add(target)
                    work.append((target, iter(sorted(links.get(target, ())))))
                    break
                if target in on_stack:
                    low[node] = min(low[node], index[target])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    group = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        group.append(member)
                        if member == node:
                            break
                    if len(group) > 1:
                        result.append(sorted(group))

    for node in sorted(links):
        if node not in index:
            visit(node)
    return result


def used_by(links):
    """{file: number of files that import it}, most used first."""
    counts = defaultdict(int)
    for targets in links.values():
        for target in targets:
            counts[target] += 1
    return dict(sorted(counts.items(), key=lambda c: (-c[1], c[0])))
