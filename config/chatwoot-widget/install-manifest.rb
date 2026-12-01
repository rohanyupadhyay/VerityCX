# Keep the dashboard manifest intact; Rails' widget helper selects the rebuilt
# entry and its dependency graph, including the new content-hashed filenames.
require 'json'

path = '/app/public/vite/.vite/manifest.json'
manifest = JSON.parse(File.read(path))
# Vite Ruby's source root is app/javascript; standalone Vite emits that prefix.
# Normalize both keys and dependency/source references to the Rails convention.
def rails_paths(value)
  case value
  when Hash
    value.to_h { |key, child| [key.delete_prefix('app/javascript/'), rails_paths(child)] }
  when Array
    value.map { |child| rails_paths(child) }
  when String
    value.delete_prefix('app/javascript/')
  else
    value
  end
end

widget = rails_paths(JSON.parse(File.read('/tmp/widget-manifest.json')))
entry = widget.delete('entrypoints/widget.js')
raise 'widget_entry_missing' unless entry

retired = manifest.keys.select { |key| key == 'entrypoints/widget.js' || key.start_with?('widget/') }
retired_assets = retired.flat_map do |key|
  asset = manifest.delete(key)
  [asset.fetch('file'), *asset.fetch('css', [])]
end
widget['entrypoints/widget.js'] = entry
merged = manifest.merge(widget)
merged.each_value do |asset|
  %w[imports dynamicImports].each do |key|
    asset.fetch(key, []).each { |dependency| merged.fetch(dependency) }
  end
  raise 'widget_asset_missing' unless File.file?("/app/public/vite/#{asset.fetch('file')}")
end
retained_assets = merged.values.flat_map { |asset| [asset.fetch('file'), *asset.fetch('css', [])] }
(retired_assets - retained_assets).uniq.each do |asset|
  [asset, "#{asset}.map"].each do |relative|
    file = "/app/public/vite/#{relative}"
    File.delete(file) if File.exist?(file)
  end
end
File.write(path, JSON.generate(merged))
